"""V4.5.3-R1 真实存档账本验收（只读）。

流程：

1. 临时 SQLite 数据库（不碰开发库）；
2. 取证：扫描 ``transfer_man``、状态语义验证、引用关系、内存能力；
3. 账本同步：提取 → 验证 → 幂等入库 → 覆盖率 → AI 条款学习；
4. 第二次同步证明幂等（新增 0）；
5. 输出真实计数与证据 JSON。

不操作游戏界面、不读进程内存、不写存档。

用法：
    backend\\.venv\\Scripts\\python.exe scripts\\v453r1_ledger_acceptance.py --save <path>
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

TMP_DIR = Path(tempfile.mkdtemp(prefix="scoutmind-v453r1-"))
os.environ["SCOUTMIND_DATABASE_URL"] = f"sqlite:///{(TMP_DIR / 'ledger.db').as_posix()}"
os.environ["SCOUTMIND_DATA_DIR"] = str(TMP_DIR / "data")

from sqlalchemy import func, select  # noqa: E402

from app.config import settings  # noqa: E402
from app.db import SessionLocal, build_engine  # noqa: E402
from app.models import (  # noqa: E402
    Base,
    Transfer,
    TransferClause,
    TransferLedgerRun,
    TransferPaymentInstallment,
)
from app.services.fm27_transfer_forensics.forensics_report import run_forensics  # noqa: E402
from app.services.transfer_ledger.sync import PassiveTransferSyncSupervisor  # noqa: E402

DEFAULT_OUT = REPO_ROOT / "artifacts" / "v4.5.3-r1" / "ledger_acceptance.json"


def _log(message: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}", flush=True)


def _row_brief(row: Transfer) -> dict[str, object]:
    return {
        "id": row.id,
        "player_uid": row.player_uid,
        "player_name": row.player_name,
        "from_club_uid": row.from_club_uid,
        "from_club_name": row.from_club_name,
        "to_club_uid": row.to_club_uid,
        "to_club_name": row.to_club_name,
        "transfer_type": row.transfer_type,
        "status": row.status,
        "transfer_date": row.transfer_date.isoformat() if row.transfer_date else None,
        "base_fee": row.base_fee,
        "terms_status": row.terms_status,
        "verification_status": row.verification_status,
    }


def _acceptance_samples(db, save_id: int) -> dict[str, object]:
    """真实验收样本：两个俱乐部、永久、租借、含条款、含分期。"""

    def _rows(*conditions, limit: int = 4):
        query = select(Transfer).where(Transfer.fm_save_id == save_id, *conditions)
        return [_row_brief(row) for row in db.scalars(query.limit(limit))]

    user_club = _rows(
        (Transfer.to_club_name.like("%埃弗顿%")) | (Transfer.from_club_name.like("%埃弗顿%")),
        limit=6,
    )
    loans = _rows(Transfer.transfer_type == "LOAN", limit=3)
    with_clauses = []
    for transfer in db.scalars(
        select(Transfer)
        .where(Transfer.fm_save_id == save_id, Transfer.terms_status == "READ_COMPLETE")
        .limit(3)
    ):
        clauses = list(
            db.scalars(select(TransferClause).where(TransferClause.transfer_id == transfer.id))
        )
        with_clauses.append(
            {
                **_row_brief(transfer),
                "clauses": [
                    {
                        "clause_type": clause.clause_type,
                        "amount": clause.amount,
                        "percentage": clause.percentage,
                        "trigger_condition": clause.trigger_condition,
                    }
                    for clause in clauses
                ],
            }
        )
    with_installments = []
    for transfer in db.scalars(
        select(Transfer)
        .join(
            TransferPaymentInstallment,
            TransferPaymentInstallment.transfer_id == Transfer.id,
        )
        .where(Transfer.fm_save_id == save_id)
        .limit(2)
    ):
        installments = list(
            db.scalars(
                select(TransferPaymentInstallment).where(
                    TransferPaymentInstallment.transfer_id == transfer.id
                )
            )
        )
        with_installments.append(
            {
                **_row_brief(transfer),
                "installments": [
                    {
                        "index": item.installment_index,
                        "count": item.installment_count,
                        "interval_months": item.interval_months,
                        "amount": item.amount,
                        "due_date": item.due_date.isoformat() if item.due_date else None,
                        "schedule_basis": item.schedule_basis,
                    }
                    for item in installments
                ],
            }
        )
    top_clubs = [
        {"club_name": name, "transfers": count}
        for name, count in db.execute(
            select(Transfer.to_club_name, func.count(Transfer.id))
            .where(Transfer.fm_save_id == save_id, Transfer.to_club_name.is_not(None))
            .group_by(Transfer.to_club_name)
            .order_by(func.count(Transfer.id).desc())
            .limit(2)
        )
    ]
    return {
        "user_club": user_club,
        "loans": loans,
        "with_clauses": with_clauses,
        "with_installments": with_installments,
        "top_buyer_clubs": top_clubs,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="V4.5.3-R1 ledger acceptance")
    parser.add_argument("--save", required=True)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()

    engine_db = build_engine(settings.database_url)
    Base.metadata.create_all(engine_db)

    _log("取证：扫描 transfer_man 与语义验证……")
    forensics = run_forensics(args.save)

    payload: dict[str, object] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "save_path": args.save,
        "forensics": forensics,
    }

    with SessionLocal() as db:
        supervisor = PassiveTransferSyncSupervisor(db)
        _log("第一次同步：提取 → 验证 → 入库 → 学习……")
        first = supervisor.sync(args.save)
        _log(f"status={first.status} counts={first.counts}")
        _log("第二次同步：验证幂等……")
        second = supervisor.sync(args.save)
        _log(f"second counts={second.counts}")

        save_id = first.save_id
        if save_id:
            total = db.scalar(
                select(func.count(Transfer.id)).where(Transfer.fm_save_id == save_id)
            ) or 0
            verified = db.scalar(
                select(func.count(Transfer.id)).where(
                    Transfer.fm_save_id == save_id,
                    Transfer.verification_status == "VERIFIED",
                )
            ) or 0
            learning = db.scalar(
                select(func.count(Transfer.id)).where(
                    Transfer.fm_save_id == save_id, Transfer.learning_eligible.is_(True)
                )
            ) or 0
            clauses = db.scalar(
                select(func.count(TransferClause.id)).where(
                    TransferClause.fm_save_id == save_id
                )
            ) or 0
            installments = db.scalar(
                select(func.count(TransferPaymentInstallment.id)).where(
                    TransferPaymentInstallment.fm_save_id == save_id
                )
            ) or 0
            runs = db.scalar(
                select(func.count(TransferLedgerRun.id)).where(
                    TransferLedgerRun.fm_save_id == save_id
                )
            ) or 0
            sample_rows = list(
                db.scalars(
                    select(Transfer)
                    .where(Transfer.fm_save_id == save_id)
                    .order_by(Transfer.transfer_date.desc())
                    .limit(8)
                )
            )
            payload["database"] = {
                "save_id": save_id,
                "transactions": int(total),
                "verified": int(verified),
                "learning_eligible": int(learning),
                "clauses": int(clauses),
                "installments": int(installments),
                "runs": int(runs),
            }
            payload["samples"] = [
                {
                    "player_uid": row.player_uid,
                    "player_name": row.player_name,
                    "from_club_name": row.from_club_name,
                    "to_club_name": row.to_club_name,
                    "transfer_type": row.transfer_type,
                    "status": row.status,
                    "transfer_date": row.transfer_date.isoformat()
                    if row.transfer_date
                    else None,
                    "base_fee": row.base_fee,
                    "terms_status": row.terms_status,
                    "verification_status": row.verification_status,
                }
                for row in sample_rows
            ]
            payload["acceptance_samples"] = _acceptance_samples(db, save_id)
        payload["first_sync"] = first.to_dict()
        payload["second_sync"] = second.to_dict()
        payload["honesty"] = {
            "real_data": True,
            "synthetic_data": False,
            "ui_automation": False,
            "memory_read": False,
            "save_write": False,
            "transfers_source": "FM27 save section transfer_man (read-only)",
            "note": (
                "只有 status=20 且球员/双方俱乐部/日期可解析的记录标为 VERIFIED；"
                "status=19 为 PENDING 候选；其余状态码保留原始值但不进入事实统计。"
                "条款触发/支付结果若存档未提供则为 UNKNOWN，不做预测。"
            ),
        }

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    _log(f"数据库计数：{payload.get('database')}")
    _log(f"证据 JSON：{out}")

    try:
        engine_db.dispose()
        for child in sorted(TMP_DIR.rglob("*"), reverse=True):
            if child.is_file():
                child.unlink()
            elif child.is_dir():
                child.rmdir()
        TMP_DIR.rmdir()
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
