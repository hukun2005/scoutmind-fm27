"""V6.2 真实存档历史窗口验收（只读）。

用法::

    python scripts/v62_history_acceptance.py "C:\\...\\hu kun-布莱顿.fm" --country England
    python scripts/v62_history_acceptance.py "C:\\...\\hu kun-埃弗顿.fm" --country England

输出 JSON：游戏日期、双窗口、transfer_man 覆盖、注册变更、历史结构探测、候选来源定级。

安全：只读存档；不写数据库；不操作游戏；不修改内存。
"""

from __future__ import annotations

import argparse
import json
import sys
import warnings
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fmsave  # noqa: E402

from app.services.fm27_transfer_forensics.history_sources import (  # noqa: E402
    candidate_status,
    inventory_candidates,
    probe_person_history,
)
from app.services.fm27_transfer_forensics.save_section_scanner import read_section  # noqa: E402
from app.services.fm27_transfer_forensics.transfer_record_discovery import (  # noqa: E402
    walk_transfer_rows,
)
from app.services.transfer_windows import select_historical_windows  # noqa: E402

TRANSFER_KINDS = (2, 3)
COMPLETED_CODE = 20


def _window_report(
    rows, players, entry: dict[str, object]
) -> dict[str, object]:
    if entry.get("status") != "SELECTED":
        return {"window": entry, "status": entry.get("status"), "reason": entry.get("reason")}
    start = date.fromisoformat(str(entry["start_date"]))
    end = date.fromisoformat(str(entry["end_date"]))
    in_window = [
        row for row in rows if row.transfer_date and start <= row.transfer_date <= end
    ]
    completed = [row for row in in_window if row.status_code == COMPLETED_CODE]
    permanent = [row for row in completed if row.kind == 2]
    loans = [row for row in completed if row.kind == 3]
    paid = [row for row in completed if (row.fee_raw or 0) > 0]
    registrations = [
        player
        for player in players
        if getattr(player, "club_join_date", None)
        and start <= player.club_join_date <= end
    ]
    registrations_age45 = [
        player
        for player in registrations
        if getattr(player, "age", None) is None or player.age <= 45
    ]
    return {
        "window": entry,
        "status": "SELECTED",
        "season_id": entry.get("season_id"),
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "transfer_man_rows": len(in_window),
        "completed": len(completed),
        "paid_completed": len(paid),
        "permanent": len(permanent),
        "loan": len(loans),
        "registration_moves": len(registrations),
        "registration_moves_age_le_45": len(registrations_age45),
        "fee_coverage_completed": (len(paid) / len(completed)) if completed else 0.0,
    }


def build_report(save_path: Path, country: str) -> dict[str, object]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        save = fmsave.open(str(save_path), strict=False)
    try:
        info = save.info
        players = list(save.players())
        walk = walk_transfer_rows(read_section(save_path, "transfer_man"))
        rows = [
            row
            for row in walk.rows
            if row.kind in TRANSFER_KINDS and row.status_code is not None
        ]
        completed = [row for row in rows if row.status_code == COMPLETED_CODE]
        months = sorted(
            {row.transfer_date.strftime("%Y-%m") for row in completed if row.transfer_date}
        )
        selection = select_historical_windows(0, info.game_date, country=country)
        windows = {
            key: _window_report(rows, players, selection[key])
            for key in ("summer", "winter")
        }
        probe = None
        try:
            probe = probe_person_history(save_path)
            career = probe.to_dict()
        except Exception as exc:  # noqa: BLE001 - 结构不符必须如实降级
            career = {"status": "STRUCTURE_MISMATCH", "error": f"{type(exc).__name__}: {exc}"}
        candidates = []
        for entry in inventory_candidates(save_path):
            candidates.append(
                {
                    **entry.to_dict(),
                    "status": candidate_status(entry, probe=probe),
                }
            )
        return {
            "save": str(save_path),
            "save_name": save_path.name,
            "game_date": info.game_date.isoformat() if info.game_date else None,
            "build": getattr(info, "build", None),
            "player_count": len(players),
            "country": country,
            "window_selection_status": selection.get("status"),
            "windows": windows,
            "transfer_man": {
                "declared_rows": walk.declared_rows,
                "parsed_rows": len(walk.rows),
                "transfer_rows": len(rows),
                "completed": len(completed),
                "completed_month_range": [months[0], months[-1]] if months else None,
                "status_counts": dict(walk.status_counts()),
            },
            "career_history": career,
            "candidates": candidates,
        }
    finally:
        save.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="V6.2 真实存档历史窗口验收")
    parser.add_argument("save", type=Path)
    parser.add_argument("--country", default="England")
    args = parser.parse_args(argv)
    report = build_report(args.save, args.country)
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
