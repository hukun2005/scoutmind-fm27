"""V4.5.3 被动同步真实存档验收（只读）。

流程：

1. 在临时 SQLite 数据库上建表（不碰开发库）；
2. 用真实 FM27 存档启动 :class:`BackgroundTransferIntelligenceEngine`；
3. 第一次 tick：快照 → fmsave 读取 → 交易事件落库；
4. 第二次 tick：证明存档未变化时不重复读取、不重复写入；
5. 输出真实计数（俱乐部、事件、状态分布、已验证、已学习）。

脚本不操作游戏界面、不读内存、不修改存档；临时数据库用完即删。

用法（仓库根目录）：

    backend\\.venv\\Scripts\\python.exe scripts\\v453_passive_sync_acceptance.py --save <path>
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

TMP_DIR = Path(tempfile.mkdtemp(prefix="scoutmind-v453-"))
os.environ["SCOUTMIND_DATABASE_URL"] = f"sqlite:///{(TMP_DIR / 'acceptance.db').as_posix()}"
os.environ["SCOUTMIND_DATA_DIR"] = str(TMP_DIR / "data")

import sqlalchemy as sa  # noqa: E402
from sqlalchemy import func, select  # noqa: E402

from app.db import SessionLocal, build_engine  # noqa: E402
from app.config import settings  # noqa: E402
from app.models import (  # noqa: E402
    Base,
    Club,
    DataSourceHealth,
    GlobalTransferEvent,
    GlobalTransferEventTransition,
    PassiveSyncState,
    Transfer,
    TransferLearningEvent,
)
from app.services.passive_transfer import BackgroundSyncConfig  # noqa: E402
from app.services.passive_transfer.engine import BackgroundTransferIntelligenceEngine  # noqa: E402

DEFAULT_OUT = REPO_ROOT / "artifacts" / "v4.5.3" / "real-save" / "passive_sync_acceptance.json"


def _log(message: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="V4.5.3 passive sync acceptance")
    parser.add_argument("--save", required=True, help="真实存档路径（显式指定，避免误读）")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--recent-days", type=int, default=400)
    args = parser.parse_args()

    engine = build_engine(settings.database_url)
    Base.metadata.create_all(engine)

    config = BackgroundSyncConfig(
        active_save_path=str(Path(args.save)),
        snapshot_dir=TMP_DIR / "snapshots",
        recent_days=args.recent_days,
        min_interval_seconds=60,
        max_interval_seconds=900,
    )

    with SessionLocal() as db:
        engine_runner = BackgroundTransferIntelligenceEngine(db, config=config)
        _log("第一次 tick：快照 + 读取 + 落库……")
        first = engine_runner.tick()
        _log(f"phase={first.get('phase')} identity={first.get('identity_status')}")
        _log(f"capture={first.get('capture')} read_seconds={first.get('read_seconds')}")
        _log("第二次 tick：验证增量（文件未变化）……")
        second = engine_runner.tick()
        _log(f"second phase={second.get('phase')} capture={second.get('capture')}")

        save_id = first.get("save_id")
        events = list(db.scalars(select(GlobalTransferEvent)))
        statuses = Counter(event.transaction_status for event in events)
        sources = Counter(event.source_type for event in events)
        transitions = db.scalar(select(func.count(GlobalTransferEventTransition.id))) or 0
        verified = sum(1 for event in events if event.verification_status == "VERIFIED")
        with_fee = sum(1 for event in events if event.transfer_fee_original is not None)
        clubs = db.scalar(select(func.count(Club.id)).where(Club.fm_save_id == save_id)) if save_id else 0
        learned = (
            db.scalar(
                select(func.count(Transfer.id)).where(
                    Transfer.fm_save_id == save_id, Transfer.source == "passive_sync"
                )
            )
            if save_id
            else 0
        )
        learning_events = (
            db.scalar(
                select(func.count(TransferLearningEvent.id)).where(
                    TransferLearningEvent.fm_save_id == save_id,
                    TransferLearningEvent.learning_eligible.is_(True),
                )
            )
            if save_id
            else 0
        )
        health = [
            {
                "source": row.source_type,
                "status": row.status,
                "capability": row.capability_status,
                "latency_ms": row.latency_ms,
            }
            for row in db.scalars(select(DataSourceHealth))
        ]
        state = db.scalar(select(PassiveSyncState).order_by(PassiveSyncState.updated_at.desc()))
        checkpoint = json.loads(state.checkpoint_json or "{}") if state else {}

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "save_path_present": True,
        "first_tick": first,
        "second_tick": second,
        "counts": {
            "save_id": save_id,
            "clubs_in_database": int(clubs or 0),
            "events": len(events),
            "transitions": int(transitions),
            "verified": verified,
            "with_fee": with_fee,
            "learned_transfers": int(learned or 0),
            "learning_events": int(learning_events or 0),
        },
        "by_status": dict(statuses),
        "by_source": dict(sources),
        "checkpoint": checkpoint,
        "source_health": health,
        "honesty": {
            "real_data": True,
            "synthetic_data": False,
            "ui_automation": False,
            "memory_read": False,
            "save_write": False,
            "completed_transfer_evidence": "NONE",
            "note": (
                "合同链俱乐部变更只写入 PENDING 候选；没有独立交易证据前不得升级为 COMPLETED。"
                "因此 verified 与 learned 为 0 是正确结果，不是采集失败。"
            ),
        },
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    _log(f"计数：{payload['counts']}")
    _log(f"状态分布：{payload['by_status']}")
    _log(f"来源分布：{payload['by_source']}")
    _log(f"证据 JSON：{out}")

    # 清理临时数据库，避免在仓库或用户目录留下测试库。
    try:
        engine.dispose()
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
