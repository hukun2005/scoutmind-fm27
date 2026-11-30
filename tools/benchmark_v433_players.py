"""ScoutMind V4.3.3 球员列表性能压测（只读）。

默认对现有真实存档数据库分别测试不同 save 的列表/筛选/排序/分页延迟。
不会写入数据库；仅执行 SELECT。

用法:
    python tools/benchmark_v433_players.py --db C:/path/to/scoutmind.db --save-id 2 --runs 7
"""
from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.analytics.players import PlayerFilter, list_players, player_facets  # noqa: E402


CASES = [
    ("全部球员 第1页", PlayerFilter()),
    ("CA≥120 排序 -ca 第1页", PlayerFilter(min_ca=120, sort="-ca")),
    ("CA≥120 排序 -ca 第3页", PlayerFilter(min_ca=120, sort="-ca")),
    ("位置组 FW + 年龄≤30 + 排序 -ca", PlayerFilter(position_group="FW", max_age=30, sort="-ca")),
    ("姓名搜索", PlayerFilter(query="e", sort="-ca")),
]


def percentile(values: list[float], ratio: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = min(len(ordered) - 1, max(0, int(round(ratio * (len(ordered) - 1)))))
    return ordered[index]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True, help="SQLite 数据库路径")
    parser.add_argument("--save-id", type=int, required=True)
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()

    engine = create_engine(f"sqlite:///{args.db}")
    latencies: dict[str, list[float]] = {name: [] for name, _ in CASES}
    facets_ms: list[float] = []
    totals: dict[str, int] = {}

    with Session(engine) as session:
        total_players = int(
            session.scalar(text("SELECT COUNT(*) FROM player_instances WHERE fm_save_id = :sid"), {"sid": args.save_id})
            or 0
        )
        print(f"save_id={args.save_id} player_instances={total_players}")

        start = time.perf_counter()
        player_facets(session, args.save_id)
        facets_ms.append((time.perf_counter() - start) * 1000)

        for name, filters in CASES:
            list_players(session, args.save_id, filters, limit=50, offset=0)  # warmup
            for run in range(args.runs):
                offset = 100 if "第3页" in name else 0
                start = time.perf_counter()
                result = list_players(session, args.save_id, filters, limit=50, offset=offset)
                elapsed = (time.perf_counter() - start) * 1000
                latencies[name].append(elapsed)
                totals[name] = int(result["total"])
                if run == 0:
                    print(f"  {name}: total={result['total']}")

    print()
    print(f"{'case':<34}{'total':>8}{'P50(ms)':>10}{'P95(ms)':>10}{'max(ms)':>10}")
    for name, _ in CASES:
        values = latencies[name]
        print(
            f"{name:<34}{totals.get(name, 0):>8}"
            f"{percentile(values, 0.5):>10.1f}{percentile(values, 0.95):>10.1f}{max(values):>10.1f}"
        )
    print(f"{'facets':<34}{'-':>8}{facets_ms[0]:>10.1f}{'-':>10}{'-':>10}")


if __name__ == "__main__":
    main()
