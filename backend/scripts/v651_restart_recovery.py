"""V6.5.1 重启恢复验收：关闭并重建数据库连接后，永久账本与采集健康仍可读取。

真实存档只读复制；不修改原存档，不接触游戏进程。
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.models import Base, CaptureHealth, FmSave, RawTransferObservation, User
from app.services import raw_transfer_ledger as raw
from app.services.transfer_ledger.extractor import extract_from_save
from app.services.transfer_ledger.reprocess import reprocess_transfer_observations

SAVES = {
    "brighton": r"C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-布莱顿.fm",
    "everton": r"C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-埃弗顿.fm",
}


def run_one(name: str, save_path: str, db_path: Path) -> dict[str, object]:
    source = Path(save_path)
    if not source.exists():
        return {"save": name, "error": f"save not found: {save_path}"}
    workdir = Path(tempfile.mkdtemp(prefix="v651-restart-save-"))
    copy_path = workdir / "copy.fm"
    shutil.copy2(source, copy_path)
    try:
        result = extract_from_save(copy_path)
    finally:
        copy_path.unlink(missing_ok=True)
        workdir.rmdir()

    url = f"sqlite:///{db_path.as_posix()}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    session = Session()
    user = User(username=f"restart-{name}")
    session.add(user)
    session.commit()
    save = FmSave(user_id=user.id, name=name, game_version=result.build, game_build=result.build)
    session.add(save)
    session.commit()
    counts = raw.record_observations(
        session,
        save.id,
        result.observation_records or result.records,
        save_scope_key=f"{name}-restart",
        game_version=result.build,
        game_date=result.game_date,
    )
    raw.update_capture_health(
        session,
        save.id,
        save_scope_key=f"{name}-restart",
        current_save_id=f"{name}-restart",
        discovered_count=counts.total,
        completed_count=counts.status_counts.get(raw.STATUS_COMPLETED, 0),
        saved_count=counts.created,
        parse_failed_count=counts.failed,
        incremental_existing_count=counts.existing,
        incremental_isolated_count=counts.isolated,
        game_date=result.game_date,
        scan_health=raw.SCAN_HEALTH_OK,
    )
    session.commit()
    first_saved = counts.created
    session.close()
    engine.dispose()

    # ---- 模拟应用重启：全新 engine / session ----
    engine2 = create_engine(url)
    Session2 = sessionmaker(bind=engine2, expire_on_commit=False)
    session2 = Session2()
    save2 = session2.scalar(select(FmSave).where(FmSave.name == name))
    rows_after = session2.execute(
        select(RawTransferObservation).where(RawTransferObservation.fm_save_id == save2.id)
    ).scalars().all()
    health = session2.scalar(
        select(CaptureHealth).where(CaptureHealth.fm_save_id == save2.id)
    )
    with_bytes = sum(1 for row in rows_after if row.row_bytes_b64)
    resume = reprocess_transfer_observations(session2, save2.id)
    session2.commit()
    session2.close()
    engine2.dispose()

    return {
        "save": name,
        "first_saved": first_saved,
        "rows_after_restart": len(rows_after),
        "rows_with_raw_bytes_after_restart": with_bytes,
        "health_after_restart": {
            "monitor_status": health.monitor_status if health else None,
            "scan_health": health.scan_health if health else None,
            "cumulative_saved_count": health.cumulative_saved_count if health else None,
            "last_success_at": str(health.last_success_at) if health and health.last_success_at else None,
        },
        "reprocess_after_restart": {
            "success": resume["success"],
            "failed": resume["failed"],
            "mismatched": resume["mismatched"],
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    out_dir = Path(args.out) if args.out else None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)

    report = {}
    for name, path in SAVES.items():
        db_path = Path(tempfile.mkdtemp(prefix="v651-restart-db-")) / f"{name}.db"
        report[name] = run_one(name, path, db_path)
        if out_dir:
            (out_dir / f"{name}_restart.json").write_text(
                json.dumps(report[name], ensure_ascii=False, indent=2), encoding="utf-8"
            )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
