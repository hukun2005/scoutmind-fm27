"""V4.5.6 本机真实验收工具（只读）。

用法（在 backend 目录）：

    python scripts/fm27_local_check.py
    python scripts/fm27_local_check.py --save "C:\\...\\hu kun-埃弗顿.fm"
    python scripts/fm27_local_check.py --save <path> --json

检查内容：

1. FM27 是否在运行；
2. 货币偏好文件是否存在、原始索引与校准结果；
3. 存档构建/游戏日期（脱敏：只输出文件名）；
4. 转会段声明行数、可解析行数；
5. 租借条款是否可读（真实字节统计）；
6. 多存档隔离（数据库中的存档与货币 profile）；
7. 后台同步状态（若本地数据库可用）。

不点击游戏、不修改存档、不上传任何数据。
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from struct import Struct

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services.currency import calibration, fm_preferences  # noqa: E402
from app.services.fm27_transfer_forensics.constants import (  # noqa: E402
    KIND_LOAN,
    KIND_PERMANENT,
    status_semantics,
)
from app.services.fm27_transfer_forensics.save_section_scanner import read_section  # noqa: E402
from app.services.fm27_transfer_forensics.transfer_record_discovery import walk_transfer_rows  # noqa: E402

DEFAULT_SAVE_DIR = Path.home() / "Documents" / "Sports Interactive" / "Football Manager 27" / "games"


def _game_running() -> dict[str, object]:
    try:
        import psutil  # type: ignore

        names = []
        for proc in psutil.process_iter(["name"]):
            name = (proc.info.get("name") or "").lower()
            if "football manager" in name or name in {"fm.exe", "fm27.exe"}:
                names.append(proc.info.get("name"))
        return {"running": bool(names), "processes": sorted(set(names))}
    except Exception:  # noqa: BLE001 - 无 psutil 时退回 tasklist
        try:
            out = subprocess.run(
                ["tasklist", "/FO", "CSV"], capture_output=True, text=True, timeout=20
            ).stdout.lower()
            hit = "football manager" in out or "fm.exe" in out
            return {"running": hit, "processes": [] if not hit else ["football manager"]}
        except Exception as exc:  # noqa: BLE001
            return {"running": None, "error": f"{type(exc).__name__}: {exc}"}


def _find_save(explicit: str | None) -> Path | None:
    if explicit:
        path = Path(explicit)
        return path if path.exists() else None
    if not DEFAULT_SAVE_DIR.exists():
        return None
    saves = sorted(DEFAULT_SAVE_DIR.glob("*.fm"), key=lambda p: p.stat().st_mtime, reverse=True)
    return saves[0] if saves else None


def _save_facts(path: Path) -> dict[str, object]:
    try:
        from app.services.passive_transfer.sources import read_save_facts

        facts = read_save_facts(path, max_observations=0)
        return {
            "readable": True,
            "file": path.name,
            "game_build": facts.game_build,
            "game_date": facts.game_date.isoformat() if facts.game_date else None,
            "clubs": len(facts.clubs),
            "players": len(facts.player_names),
        }
    except Exception as exc:  # noqa: BLE001
        return {"readable": False, "file": path.name, "error": f"{type(exc).__name__}: {exc}"}


def _transfer_scan(path: Path) -> dict[str, object]:
    try:
        data = read_section(path, "transfer_man")
        from fmsave.readers import transfer_offers as module

        declared = int(Struct("<I").unpack_from(data, module._PRIMARY_COUNT_AT)[0])
        walk = walk_transfer_rows(data)
        kinds = {KIND_PERMANENT: 0, KIND_LOAN: 0}
        loan_with_terms = 0
        loan_future_blocks = 0
        status_named: dict[str, int] = {}
        for row in walk.rows:
            if row.kind in kinds:
                kinds[row.kind] += 1
            if row.kind == KIND_LOAN:
                if row.terms.present:
                    loan_with_terms += 1
                loan_future_blocks += len(row.terms.loan_future_terms)
            if row.status_code is not None:
                label = status_semantics(row.status_code).status
                status_named[label] = status_named.get(label, 0) + 1
        return {
            "readable": True,
            "declared_rows": declared,
            "rows_boundary_parsed": walk.parsed_rows,
            "empty_slots": walk.empty_slots,
            "rows_not_walked": max(0, declared - walk.parsed_rows - walk.empty_slots),
            "non_transfer_rows": walk.non_transfer_rows,
            "unreadable_transfer_rows": walk.unreadable_transfer_rows,
            "status_breakdown": status_named,
            "walk_error": walk.error,
            "permanent_rows": kinds[KIND_PERMANENT],
            "loan_rows": kinds[KIND_LOAN],
            "loan_rows_with_terms": loan_with_terms,
            "loan_unparsed_future_blocks": loan_future_blocks,
        }
    except Exception as exc:  # noqa: BLE001
        return {"readable": False, "error": f"{type(exc).__name__}: {exc}"}


def _db_status() -> dict[str, object]:
    try:
        from sqlalchemy import select, func

        from app.db import SessionLocal
        from app.models import FmSave, SaveCurrencyProfile

        with SessionLocal() as db:
            saves = list(db.scalars(select(FmSave).order_by(FmSave.id.asc())))
            profiles = {
                int(row.fm_save_id): {
                    "currency": row.currency,
                    "status": row.status,
                    "source": row.source,
                }
                for row in db.scalars(select(SaveCurrencyProfile))
            }
            currency_by_save = {
                save.id: profiles.get(save.id)
                for save in saves
            }
            return {
                "save_count": len(saves),
                "saves": [
                    {
                        "name": save.name,
                        "game_build": save.game_build,
                        "is_active": save.is_active,
                        "currency_profile": currency_by_save.get(save.id),
                    }
                    for save in saves
                ],
            }
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "error": f"{type(exc).__name__}: {exc}"}


def run_check(save_path: str | None) -> dict[str, object]:
    save = _find_save(save_path)
    facts = _save_facts(save) if save else None
    build = facts.get("game_build") if facts else None
    pref = fm_preferences.read_currency_preference(game_build=build)  # type: ignore[arg-type]
    result: dict[str, object] = {
        "game": _game_running(),
        "preferences": {
            "available": pref.available,
            "directory": pref.directory,
            "selected_currency_index": pref.selected_currency_index,
            "mapping_status": pref.mapping_status,
            "detected_iso": pref.detected_iso,
            "mapping_reason": pref.mapping_reason,
            "fingerprint": pref.fingerprint,
        },
        "calibration": {
            "verified": [
                item.to_dict()
                for item in calibration.all_calibrations()
                if item.verification == calibration.MAPPING_VERIFIED
            ],
        },
        "save": facts,
        "transfers": _transfer_scan(save) if save else None,
        "database": _db_status(),
        "notes": [
            "全部检查为只读：不修改存档、不点击游戏、不上传数据。",
            "未校准索引的 detected_iso 恒为 None；不会自动换算。",
        ],
    }
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", help="存档路径（默认取游戏目录最新 .fm）")
    parser.add_argument("--json", action="store_true", help="输出完整 JSON")
    args = parser.parse_args()
    report = run_check(args.save)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    print("ScoutMind FM27 V4.5.7 本机验收（只读）")
    game = report["game"]  # type: ignore[index]
    print(f"- 游戏进程：{'运行中' if game.get('running') else '未检测到'}")
    pref = report["preferences"]  # type: ignore[index]
    if pref.get("available"):
        print(
            f"- 货币偏好：索引 {pref.get('selected_currency_index')} / "
            f"{pref.get('mapping_status')} / detected={pref.get('detected_iso')}"
        )
    else:
        print(f"- 货币偏好：不可用（{pref.get('mapping_reason')}）")
    save = report.get("save")
    if isinstance(save, dict):
        print(f"- 存档：{save.get('file')} · 构建 {save.get('game_build')} · 日期 {save.get('game_date')}")
        if not save.get("readable"):
            print(f"  读取失败：{save.get('error')}")
    transfers = report.get("transfers")
    if isinstance(transfers, dict) and transfers.get("readable"):
        print(
            f"- 转会：声明 {transfers.get('declared_rows')} 行 / "
            f"永久 {transfers.get('permanent_rows')} / 租借 {transfers.get('loan_rows')} / "
            f"租借含条款 {transfers.get('loan_rows_with_terms')}"
        )
        print(
            f"  逐层：边界可解析 {transfers.get('rows_boundary_parsed')} / "
            f"空槽 {transfers.get('empty_slots')} / 未遍历 {transfers.get('rows_not_walked')} / "
            f"非转会行 {transfers.get('non_transfer_rows')} / "
            f"字段不可读 {transfers.get('unreadable_transfer_rows')}"
        )
        print(f"  状态：{transfers.get('status_breakdown')}")
    db = report.get("database")
    if isinstance(db, dict) and db.get("save_count") is not None:
        print(f"- 数据库存档：{db.get('save_count')} 个（货币状态按存档隔离）")
    print("- 全部为只读检查，未修改游戏或存档。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
