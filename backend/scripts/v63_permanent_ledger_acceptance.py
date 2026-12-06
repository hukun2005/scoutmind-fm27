"""V6.3 永久原始交易账本 — 真实存档验收。

只读打开布莱顿 / 埃弗顿真实存档，读取 ``transfer_man`` 原始交易，
写进一个**临时 SQLite**（不碰生产库），并验证：

1. 能捕获多少真实交易（按生命周期状态统计）；
2. 捕获后即使源账本被清空（模拟 FM27 结束窗口清行），ScoutMind 仍保留全部记录；
3. 重复扫描幂等、不重复入库。

用法：``python scripts/v63_permanent_ledger_acceptance.py``
"""

from __future__ import annotations

import collections
import json
import sys
import tempfile
from datetime import date
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.models import Base, FmSave, RawTransferObservation, User
from app.services import raw_transfer_ledger as raw
from app.services.transfer_ledger.sync import PassiveTransferRuntimeReader

SAVES = {
    "brighton": r"C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-布莱顿.fm",
    "everton": r"C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-埃弗顿.fm",
}


def _session() -> Session:
    tmp = Path(tempfile.mkdtemp(prefix="v63-accept-"))
    engine = create_engine(f"sqlite:///{(tmp / 'accept.db').as_posix()}")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)()


def _count(session: Session, save_id: int) -> int:
    return len(
        session.execute(
            select(RawTransferObservation.id).where(
                RawTransferObservation.fm_save_id == save_id
            )
        ).scalars().all()
    )


def run(name: str, path: str) -> dict:
    out: dict = {"save_path": path}
    if not Path(path).exists():
        return {"error": f"save not found: {path}"}
    reader = PassiveTransferRuntimeReader()
    result = reader.read(path)
    out["game_date"] = str(result.game_date) if result.game_date else None
    out["build"] = result.build
    out["records_read"] = len(result.records)

    session = _session()
    try:
        user = User(username=f"accept-{name}")
        session.add(user)
        session.commit()
        save = FmSave(user_id=user.id, name=name, game_version=result.build, game_build=result.build)
        session.add(save)
        session.commit()

        counts = raw.record_observations(
            session,
            save.id,
            result.records,
            save_scope_key=f"{name}-scope",
            game_version=result.build,
            game_date=result.game_date,
        )
        session.commit()
        out["captured"] = {
            "total": counts.total,
            "created": counts.created,
            "existing": counts.existing,
            "isolated": counts.isolated,
            "failed": counts.failed,
            "reconciled": counts.reconciled,
            "status_counts": dict(counts.status_counts),
            "completed": counts.status_counts.get(raw.STATUS_COMPLETED, 0),
        }
        raw.update_capture_health(
            session,
            save.id,
            save_scope_key=f"{name}-scope",
            current_save_id=f"{name}-scope",
            discovered_count=counts.total,
            completed_count=out["captured"]["completed"],
            saved_count=counts.created,
            parse_failed_count=counts.failed,
            incremental_existing_count=counts.existing,
            incremental_isolated_count=counts.isolated,
            incremental_failed_count=counts.failed,
            game_date=result.game_date,
            scan_health=raw.SCAN_HEALTH_OK,
        )
        session.commit()
        first_total = _count(session, save.id)

        # 幂等：重复扫描同一批
        again = raw.record_observations(
            session, save.id, result.records, save_scope_key=f"{name}-scope"
        )
        session.commit()
        raw.update_capture_health(
            session,
            save.id,
            save_scope_key=f"{name}-scope",
            current_save_id=f"{name}-scope",
            discovered_count=again.total,
            completed_count=out["captured"]["completed"],
            saved_count=again.created,
            incremental_existing_count=again.existing,
            game_date=result.game_date,
            scan_health=raw.SCAN_HEALTH_OK,
        )
        session.commit()
        out["rescan"] = {
            "created": again.created,
            "existing": again.existing,
            "reconciled": again.reconciled,
        }

        # 永久性：模拟 FM27 结束窗口后清空账本（给空记录），旧快照必须仍在
        raw.record_observations(session, save.id, [], save_scope_key=f"{name}-scope")
        session.commit()
        out["after_source_cleared"] = _count(session, save.id)
        out["permanence_holds"] = out["after_source_cleared"] == first_total and first_total > 0

        health = raw.update_capture_health(
            session,
            save.id,
            save_scope_key=f"{name}-scope",
            current_save_id=f"{name}-scope",
            discovered_count=0,
            completed_count=out["captured"]["completed"],
            saved_count=0,
            game_date=result.game_date,
            scan_health=raw.SCAN_HEALTH_OK,
        )
        session.commit()
        out["health"] = raw.health_payload(health)
        out["cumulative_holds_after_rescan_and_clear"] = (
            health.cumulative_saved_count == first_total
            and health.cumulative_completed_count == out["captured"]["completed"]
        )

        # 状态分布（数据库口径）
        statuses = collections.Counter(
            row[0]
            for row in session.execute(
                select(RawTransferObservation.transfer_status).where(
                    RawTransferObservation.fm_save_id == save.id
                )
            )
        )
        out["db_status_counts"] = dict(statuses)
    finally:
        session.close()
    return out


def main() -> int:
    report = {name: run(name, path) for name, path in SAVES.items()}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
