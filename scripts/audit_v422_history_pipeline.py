"""V4.2.2 历史快照链路审计 / canonical 安全重处理工具。

默认 **只读**：打开 SQLite 后逐层统计“原始快照 → 可用观测点 → 可分析球员”，
并给出每类排除原因的球员数量，输出人类可读报告或 ``--json``。

只有在显式传入 ``--apply-canonicals`` 时才会写入
``player_observation_canonicals``（复算 canonical），且：

* 不会删除任何原始快照；
* 不会覆盖 ``resolved_manual`` / ``excluded`` 的人工决策；
* 按 ``(save_id, player_instance_id, game_date)`` 幂等 upsert，可重复执行、可中断后重跑。

用法::

    python scripts/audit_v422_history_pipeline.py --database "%TEMP%\\sm-v4-05\\real.db"
    python scripts/audit_v422_history_pipeline.py --database ... --save-id 2 --json
    python scripts/audit_v422_history_pipeline.py --database ... --save-id 2 --apply-canonicals
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))


def _print_human(save_id: int, data: dict) -> None:
    layers = data["layers"]
    print(f"\n== 存档 {save_id} 历史快照链路 ==")
    for key, value in layers.items():
        print(f"  {key:44s} {value}")
    print("  canonical_status:", data["canonical_status"])
    print("  excluded:", data["excluded"])
    print("  game_dates:", data["game_dates"])
    print(f"  结论: {data.get('conclusion') or data.get('note')}")


def main() -> int:
    parser = argparse.ArgumentParser(description="历史快照链路审计（只读）")
    parser.add_argument("--database", required=True, help="SQLite 数据库路径")
    parser.add_argument("--save-id", type=int, default=None, help="存档 ID；省略时审计所有存档")
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    parser.add_argument(
        "--apply-canonicals",
        action="store_true",
        help="显式写入 canonical 复算结果（不删除原始快照，不覆盖人工决策）",
    )
    parser.add_argument("--dry-run-canonicals", action="store_true", help="只预览 canonical 复算影响数量")
    args = parser.parse_args()

    path = Path(args.database)
    if not path.exists():
        print(f"数据库不存在：{path}", file=sys.stderr)
        return 2

    mode = "rw" if args.apply_canonicals else "ro"
    os.environ["SCOUTMIND_DATABASE_URL"] = f"sqlite:///file:{path.as_posix()}?mode={mode}&uri=true"

    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session

    from app.analytics.history_pipeline import audit, diagnose_empty
    from app.models import FmSave
    from app.quality.dedup import build_canonicals

    engine = create_engine(os.environ["SCOUTMIND_DATABASE_URL"], future=True)
    results: list[dict] = []
    with Session(engine) as session:
        save_ids = [args.save_id] if args.save_id else [
            int(value) for value in session.scalars(select(FmSave.id).order_by(FmSave.id))
        ]
        for save_id in save_ids:
            data = audit(session, save_id)
            diagnosis = diagnose_empty(session, save_id)
            data["conclusion"] = f"{diagnosis['code']}: {diagnosis['message']}"
            if args.apply_canonicals or args.dry_run_canonicals:
                data["canonical_rebuild"] = build_canonicals(
                    session, save_id, dry_run=not args.apply_canonicals
                )
            results.append(data)
            if not args.json:
                _print_human(save_id, data)
                if "canonical_rebuild" in data:
                    print("  canonical_rebuild:", json.dumps(data["canonical_rebuild"], ensure_ascii=False))
    engine.dispose()

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
