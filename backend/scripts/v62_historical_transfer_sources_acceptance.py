"""V6.2 历史转会数据源适配层 — 双真实存档验收。

只读打开布莱顿 / 埃弗顿真实存档，用 ``historical_transfer_sources`` 适配层
读取 ``finances()`` 与 ``player_season_history()``，输出真实统计（不写数据库）。

币种按存档基础货币处理（英格兰档 = GBP），金额口径明确标注为俱乐部月度聚合。
"""

from __future__ import annotations

import collections
import json
import sys
from datetime import date
from pathlib import Path

from app.services import historical_transfer_sources as hs

SAVES = {
    "brighton": r"C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-布莱顿.fm",
    "everton": r"C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-埃弗顿.fm",
}


def _finance_stats(records: list[hs.ClubFinanceMonthRecord]) -> dict:
    months = sorted({r.month for r in records})
    clubs = {r.club_uid for r in records}
    nz = [r for r in records if r.net_transfers not in (None, 0)]
    by_month = collections.defaultdict(int)
    for r in nz:
        by_month[r.month] += abs(r.net_transfers or 0)
    return {
        "rows": len(records),
        "distinct_clubs": len(clubs),
        "month_count": len(months),
        "month_min": months[0].isoformat() if months else None,
        "month_max": months[-1].isoformat() if months else None,
        "non_zero_net_transfer_rows": len(nz),
        "sum_abs_net_transfers": sum(abs(r.net_transfers or 0) for r in nz),
        "max_abs_net_transfers": max((abs(r.net_transfers or 0) for r in nz), default=0),
        "currency": records[0].currency if records else "GBP",
        "granularity": records[0].granularity if records else "AGGREGATE",
        "monthly_abs_net_transfers": {m.isoformat(): v for m, v in sorted(by_month.items())},
    }


def _season_stats(records: list[hs.PlayerSeasonClubRecord]) -> dict:
    years = sorted({r.season_year for r in records if r.season_year is not None})
    by_player = collections.defaultdict(set)
    for r in records:
        if r.player_uid:
            by_player[r.player_uid].add(r.club_uid)
    multi = {uid: clubs for uid, clubs in by_player.items() if len(clubs) > 1}
    return {
        "rows": len(records),
        "season_year_min": years[0] if years else None,
        "season_year_max": years[-1] if years else None,
        "distinct_clubs": len({r.club_uid for r in records}),
        "players_with_multiple_clubs_across_seasons": len(multi),
    }


def main() -> int:
    out: dict = {}
    for name, path in SAVES.items():
        if not Path(path).exists():
            out[name] = {"error": f"save not found: {path}"}
            continue
        print(f"== {name}: {path}", flush=True)
        fm = hs.read_finance_months(path, currency="GBP")
        sh = hs.read_player_season_history(path)
        out[name] = {
            "save_path": path,
            "finance_month": _finance_stats(fm),
            "player_season_club": _season_stats(sh),
        }
        print(f"   finance rows={out[name]['finance_month']['rows']} "
              f"months={out[name]['finance_month']['month_count']} "
              f"nz={out[name]['finance_month']['non_zero_net_transfer_rows']}", flush=True)
        print(f"   season rows={out[name]['player_season_club']['rows']} "
              f"years={out[name]['player_season_club']['season_year_min']}.."
              f"{out[name]['player_season_club']['season_year_max']} "
              f"multi={out[name]['player_season_club']['players_with_multiple_clubs_across_seasons']}", flush=True)

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
