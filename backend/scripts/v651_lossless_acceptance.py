"""V6.5.1 无损证据与永久重新解析 — 真实存档验收。

流程（不修改真实存档）：

1. 把真实存档复制到临时目录，从副本解析（证明可离线）；
2. 写入临时 SQLite，统计原始行字节 / 条款块 / 生命周期 / 费用；
3. 删除存档副本后，从永久账本重新解析（证明不依赖原始存档）；
4. 重复扫描验证幂等；
5. 输出 JSON 证据。

用法::

    python scripts/v651_lossless_acceptance.py --out ..\\docs\\v6.5.1\\evidence
"""

from __future__ import annotations

import argparse
import base64
import json
import shutil
import tempfile
import time
from collections import Counter
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.models import Base, FmSave, RawTransferObservation, TransferReprocessRun, User
from app.services import raw_transfer_ledger as raw
from app.services.transfer_ledger.extractor import extract_from_save
from app.services.transfer_ledger.reprocess import reprocess_transfer_observations

SAVES = {
    "brighton": r"C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-布莱顿.fm",
    "everton": r"C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-埃弗顿.fm",
}


def _session() -> Session:
    tmp = Path(tempfile.mkdtemp(prefix="v651-accept-"))
    engine = create_engine(f"sqlite:///{(tmp / 'accept.db').as_posix()}")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)()


def run_one(name: str, save_path: str) -> dict[str, object]:
    source = Path(save_path)
    if not source.exists():
        return {"save": name, "error": f"save not found: {save_path}"}

    workdir = Path(tempfile.mkdtemp(prefix="v651-save-"))
    copy_path = workdir / "copy.fm"
    shutil.copy2(source, copy_path)

    t0 = time.perf_counter()
    result = extract_from_save(copy_path)
    extract_s = time.perf_counter() - t0

    session = _session()
    try:
        user = User(username=f"v651-{name}")
        session.add(user)
        session.commit()
        save = FmSave(user_id=user.id, name=name, game_version=result.build, game_build=result.build)
        session.add(save)
        session.commit()

        t1 = time.perf_counter()
        counts = raw.record_observations(
            session,
            save.id,
            result.observation_records or result.records,
            save_scope_key=f"{name}-v651",
            game_version=result.build,
            game_date=result.game_date,
        )
        session.commit()
        store_s = time.perf_counter() - t1

        rows = session.execute(
            select(RawTransferObservation).where(RawTransferObservation.fm_save_id == save.id)
        ).scalars().all()
        bytes_total = 0
        blocks = 0
        for row in rows:
            if row.row_bytes_b64:
                bytes_total += len(base64.b64decode(row.row_bytes_b64))
            if row.clause_block_b64:
                blocks += 1

        lifecycle = Counter(row.transfer_status for row in rows)
        parser_versions = Counter(row.parser_version for row in rows)

        # 删除存档副本，证明后续重新解析不依赖原始存档
        copy_path.unlink()
        workdir.rmdir()

        t2 = time.perf_counter()
        reprocess = reprocess_transfer_observations(session, save.id)
        session.commit()
        reprocess_s = time.perf_counter() - t2

        # 幂等：再次写入同一批（存档已删除，但这里用内存结果模拟重扫同一内容）
        again = raw.record_observations(
            session,
            save.id,
            result.observation_records or result.records,
            save_scope_key=f"{name}-v651",
        )
        session.commit()

        run_rows = session.execute(
            select(TransferReprocessRun).where(TransferReprocessRun.fm_save_id == save.id)
        ).scalars().all()

        return {
            "save": name,
            "game_date": str(result.game_date) if result.game_date else None,
            "build": result.build,
            "schema": result.schema,
            "source_deleted_before_reprocess": True,
            "extract_seconds": round(extract_s, 3),
            "store_seconds": round(store_s, 3),
            "reprocess_seconds": round(reprocess_s, 3),
            "observations_total": counts.total,
            "observations_created": counts.created,
            "observations_existing": counts.existing,
            "observations_failed": counts.failed,
            "observations_isolated": counts.isolated,
            "reconciled": counts.reconciled,
            "lifecycle": dict(lifecycle),
            "rows_with_raw_bytes": sum(1 for row in rows if row.row_bytes_b64),
            "raw_bytes_total": bytes_total,
            "rows_with_clause_block": blocks,
            "parser_versions": dict(parser_versions),
            "reprocess": {
                "total": reprocess["total"],
                "success": reprocess["success"],
                "failed": reprocess["failed"],
                "mismatched": reprocess["mismatched"],
                "clause_total": reprocess["clause_total"],
                "run_status": dict(Counter(run.status for run in run_rows)),
            },
            "rescan_created": again.created,
            "rescan_existing": again.existing,
            "rescan_reconciled": again.reconciled,
        }
    finally:
        session.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="V6.5.1 无损证据真实存档验收")
    parser.add_argument("--out", default=None)
    parser.add_argument("--save", action="append", default=None)
    args = parser.parse_args()

    targets = dict(SAVES)
    if args.save:
        targets = {}
        for item in args.save:
            name, _, path = item.partition("=")
            targets[name] = path

    out_dir = Path(args.out) if args.out else None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)

    report: dict[str, object] = {}
    for name, path in targets.items():
        report[name] = run_one(name, path)
        if out_dir:
            target = out_dir / f"{name}_v651.json"
            target.write_text(
                json.dumps(report[name], ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(f"written {target}")
    print(json.dumps(report, ensure_ascii=False, indent=2)[:4000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
