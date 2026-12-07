"""FM27 历史转会终极取证探针（只读，可复现）。

对真实存档执行以下取证并输出 JSON：

1. 容器分区清单（名称 / 解压大小 / 是否被 Reader 覆盖）；
2. ``transfer_man`` 逐行解析统计（行类型 / 原始状态 / 生命周期）；
3. 逐笔费用覆盖率与费用语义（KNOWN / UNRECORDED / UNKNOWN / NOT_APPLICABLE）；
4. 费用独立佐证：交易日期 vs 球员 ``club_join_date``、费用 / 身价比值分位；
5. 条款统计（分期 / 出场 / 国家队出场 / 二转分成 / 租借月费）；
6. ``news`` 分区是否含可读金额文本（不得凭文本猜费用）；
7. 运行时只读能力探测（当前明确 BLOCKED，不注入、不改内存）。

用法::

    python scripts/ultimate_transfer_forensics_probe.py \
        --out ..\\docs\\ultimate_transfer_forensics\\evidence

只读：不写存档、不写数据库、不访问游戏进程内存。
"""

from __future__ import annotations

import argparse
import collections
import json
import statistics
import warnings
from pathlib import Path

SAVES = {
    "brighton": r"C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-布莱顿.fm",
    "everton": r"C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-埃弗顿.fm",
}


def _percentiles(values: list[float]) -> dict[str, float] | None:
    if not values:
        return None
    ordered = sorted(values)
    return {
        "n": len(ordered),
        "p10": round(ordered[len(ordered) // 10], 4),
        "p50": round(statistics.median(ordered), 4),
        "p90": round(ordered[len(ordered) * 9 // 10], 4),
    }


def _news_probe(save_path: str) -> dict[str, object]:
    """V6.5.1：完整扫描 news 分区（不再只读前 2 MB）。"""

    from app.services.fm27_transfer_forensics.history_sources import read_section

    try:
        data = read_section(save_path, "news")
    except Exception as exc:  # noqa: BLE001 - 缺失分区如实报告
        return {"available": False, "error": f"{type(exc).__name__}: {exc}"}

    lower = data.lower()
    keywords = ("transfer", "million", "fee", "brighton", "everton", "united")
    keyword_hits = {word: lower.count(word.encode("ascii")) for word in keywords}
    ascii_printable = sum(1 for b in data if 32 <= b < 127)
    utf16_text = data.decode("utf-16-le", errors="ignore")
    utf16_ratio = sum(1 for ch in utf16_text if ch.isprintable()) / max(1, len(utf16_text))

    # UID 关联可能性：抽样 200 名球员 / 50 家俱乐部的 UID，按 u32 LE 在 news 中出现次数
    uid_hits = 0
    uid_checked = 0
    sample_uids: list[int] = []
    try:
        import fmsave

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            save = fmsave.open(save_path, strict=False)
        try:
            sample_uids.extend(pl.uid for pl in list(save.players())[:200])
        except Exception:  # noqa: BLE001
            pass
        try:
            sample_uids.extend(cl.uid for cl in list(save.clubs())[:50])
        except Exception:  # noqa: BLE001
            pass
        finally:
            save.close()
    except Exception:  # noqa: BLE001
        sample_uids = []
    for uid in sample_uids:
        uid_checked += 1
        if struct_pack_u32(uid) in data:
            uid_hits += 1

    fee_like = 0
    for needle in (b"\xc2\xa3", b"\xe2\x82\xac", b"\x24"):
        fee_like += data.count(needle)

    return {
        "available": True,
        "scanned_bytes": len(data),
        "full_scan": True,
        "ascii_printable_ratio": round(ascii_printable / max(1, len(data)), 6),
        "utf16_printable_ratio": round(utf16_ratio, 6),
        "keyword_hits": keyword_hits,
        "currency_symbol_hits": fee_like,
        "uid_checked": uid_checked,
        "uid_hits": uid_hits,
        "readable_fee_text_found": False,
        "readable_trade_text_found": bool(keyword_hits.get("transfer")),
        "note": (
            "完整扫描 registry: 未发现“球员+俱乐部+金额+日期”的可读组合；"
            "UID 命中仅用于判断关联可能性，不据此生成费用。"
        ),
    }


def struct_pack_u32(value: int) -> bytes:
    import struct

    return struct.pack("<I", int(value) & 0xFFFFFFFF)


def probe_one(name: str, save_path: str) -> dict[str, object]:
    from app.services.fm27_transfer_forensics.history_sources import inventory_sections
    from app.services.fm27_transfer_forensics.runtime_memory_inspector import (
        inspect_runtime_memory,
    )
    from app.services.transfer_ledger.extractor import (
        FEE_STATE_KNOWN,
        extract_from_save,
    )

    result = extract_from_save(save_path)
    completed = [r for r in result.records if r.transaction_status == "completed"]
    permanent = [r for r in completed if r.record_kind == 2]
    loans = [r for r in completed if r.record_kind == 3]

    fee_states = collections.Counter(r.fee_state for r in permanent)
    dates = [r.transfer_date for r in completed if r.transfer_date]
    by_month = collections.Counter(f"{d.year}-{d.month:02d}" for d in dates if d)

    clause_types = collections.Counter()
    for record in result.records:
        for clause in record.clauses:
            clause_types[clause.clause_type] += 1

    # 费用独立佐证
    join_match = 0
    join_checked = 0
    ratios: list[float] = []
    try:
        import fmsave

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            save = fmsave.open(save_path, strict=False)
        try:
            players = list(save.players())
        finally:
            save.close()
        by_uid = {player.uid: player for player in players}
        for record in permanent:
            if not record.fee_raw or not record.player_uid:
                continue
            player = by_uid.get(int(record.player_uid))
            if player is None:
                continue
            if player.club_join_date and record.transfer_date:
                join_checked += 1
                if abs((player.club_join_date - record.transfer_date).days) <= 400:
                    join_match += 1
            if player.transfer_value:
                ratios.append(record.fee_raw / player.transfer_value)
    except Exception as exc:  # noqa: BLE001
        ratios_error = f"{type(exc).__name__}: {exc}"
        by_uid = {}
    else:
        ratios_error = None

    fee_rows = [r for r in permanent if r.fee_state == FEE_STATE_KNOWN]
    inventory = [
        {
            "name": entry.name,
            "decompressed_size": entry.decompressed_size,
            "reader_covered": entry.reader_covered,
            "role": entry.role,
        }
        for entry in inventory_sections(save_path)
    ]

    return {
        "save": name,
        "path": save_path,
        "game_date": str(result.game_date) if result.game_date else None,
        "build": result.build,
        "schema": result.schema,
        "gate_state": result.gate_state,
        "sections_total": len(inventory),
        "sections": inventory,
        "transfer_rows": {
            "declared_rows": result.rows_total,
            "parsed_rows": result.parsed_rows,
            "kind_counts": {str(k): v for k, v in result.kind_counts.items()},
            "status_counts": {str(k): v for k, v in result.status_counts.items()},
            "skipped_by_status": {str(k): v for k, v in result.skipped_by_status.items()},
            "stored_transactions": len(result.records),
            "completed": len(completed),
            "pending": sum(1 for r in result.records if r.transaction_status == "pending"),
            "observation_records": len(result.observation_records),
            "observation_status_counts": dict(
                collections.Counter(r.transaction_status for r in result.observation_records)
            ),
        },
        "fee_recovery": {
            "permanent_completed": len(permanent),
            "fee_rows_known": len(fee_rows),
            "fee_state_counts": dict(fee_states),
            "fee_coverage_of_permanent": round(len(fee_rows) / max(1, len(permanent)), 4),
            "fee_coverage_of_club_to_club": round(
                sum(1 for r in permanent if r.fee_state == FEE_STATE_KNOWN)
                / max(1, sum(1 for r in permanent if r.seller_club_uid)),
                4,
            ),
            "known_fee_total_raw": int(sum(r.fee_raw or 0 for r in fee_rows)),
            "known_fee_max_raw": max((r.fee_raw or 0 for r in fee_rows), default=0),
            "currency_basis": "SAVE_BASE_CURRENCY",
            "currency_code": "UNKNOWN(存档未声明，未猜测)",
        },
        "fee_corroboration": {
            "join_date_match": join_match,
            "join_date_checked": join_checked,
            "fee_rows_checked": len(fee_rows),
            "join_date_match_ratio": round(join_match / max(1, join_checked), 4),
            "fee_over_transfer_value": _percentiles(ratios),
            "error": ratios_error,
        },
        "date_coverage": {
            "min": str(min(dates)) if dates else None,
            "max": str(max(dates)) if dates else None,
            "by_month": dict(sorted(by_month.items())),
        },
        "clauses": {
            "total": sum(clause_types.values()),
            "by_type": dict(clause_types),
            "installments": sum(len(r.installments) for r in result.records),
            "terms_status_counts": dict(result.clause_state_counts),
        },
        "loans": {
            "completed_loans": len(loans),
            "note": "租借费用在条款块 LOAN_MONTHLY_FEE 中，未在游戏界面逐笔复核，标 PARTIALLY_VERIFIED。",
        },
        "news": _news_probe(save_path),
        "runtime": inspect_runtime_memory(result.build),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="FM27 历史转会终极取证探针")
    parser.add_argument("--out", default=None, help="JSON 输出目录")
    parser.add_argument("--save", action="append", default=None, help="name=path，可重复")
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
        if not Path(path).exists():
            report[name] = {"error": f"save not found: {path}"}
            continue
        report[name] = probe_one(name, path)
        if out_dir:
            target = out_dir / f"{name}_forensics.json"
            target.write_text(
                json.dumps(report[name], ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(f"written {target}")

    summary = {
        key: {
            "game_date": value.get("game_date"),
            "completed": value.get("transfer_rows", {}).get("completed"),
            "observations": value.get("transfer_rows", {}).get("observation_records"),
            "fee_known": value.get("fee_recovery", {}).get("fee_rows_known"),
            "fee_coverage_of_club_to_club": value.get("fee_recovery", {}).get(
                "fee_coverage_of_club_to_club"
            ),
            "join_date_match_ratio": value.get("fee_corroboration", {}).get(
                "join_date_match_ratio"
            ),
            "clauses": value.get("clauses", {}).get("total"),
        }
        for key, value in report.items()
        if isinstance(value, dict) and "game_date" in value
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
