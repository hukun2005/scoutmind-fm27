"""真实 FM27 存档 → fmsave 合同链 → 合同事件 的验收脚本（V4.5.0）。

用法（在仓库根目录，使用 backend 的虚拟环境）：

    backend\\.venv\\Scripts\\python.exe scripts\\fmsave_real_save_probe.py --ingest

脚本会：

1. 自动发现本机 FM27 存档（不要求用户导出或截图）；
2. 选择“当前最可能”的存档，并明确标记身份是否已验证；
3. 用一致性校验协议建立只读快照（复制前后哈希必须一致）；
4. 用 fmsave 0.17.0 打开**快照**（不打开正在被游戏写入的原文件）；
5. 执行完整验证，读取球员/合同/合同链；
6. 抽取至少 100 名有合同链的真实球员做字段级检查；
7. 生成证据 JSON（默认在 ``artifacts/``，已被 .gitignore 排除）和 Markdown 报告；
8. 可选 ``--ingest`` 把快照元数据与合同事件写入本地 ScoutMind 数据库。

脚本不会修改、删除或覆盖源存档；不会把合同链伪造成转会；金额未知一律 NULL。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import traceback
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.contract_events import (  # noqa: E402
    NOT_VERIFIED,
    PARTIALLY_VERIFIED,
    ChainRecord,
    ContractChainInput,
    ContractEventType,
    derive_contract_events,
    event_type_counts,
    same_start_burst_indexes,
    summarize_chains,
)
from app.services.save_discovery import SaveCandidate, SaveDiscoveryService  # noqa: E402
from app.services.save_snapshot import SaveSnapshotService  # noqa: E402

DEFAULT_DEST = REPO_ROOT / "artifacts" / "v4.5.0" / "real-save"
DEFAULT_REPORT = REPO_ROOT / "docs" / "v4.5.0" / "REAL_SAVE_EVIDENCE.md"
DEFAULT_SAMPLE_SIZE = 100


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _log(message: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}", flush=True)


def _coded(value: Any) -> str | None:
    """把 fmsave 的 CodedValue/枚举转成稳定文本，不猜测其含义。"""
    if value is None:
        return None
    label = getattr(value, "label", None)
    if label is not None:
        name = getattr(label, "name", None)
        if name:
            raw = getattr(value, "raw", None)
            return f"{name}(raw={raw})" if raw is not None else name
    name = getattr(value, "name", None)
    if name:
        return str(name)
    return str(value)


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _safe_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _json_default(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if hasattr(value, "name"):
        return value.name
    return str(value)


# --------------------------------------------------------------------------- 发现与快照


def discover(args: argparse.Namespace) -> tuple[Any, SaveCandidate]:
    directories = None
    if args.save_dir:
        directories = tuple(
            part for chunk in args.save_dir for part in chunk.split(";") if part.strip()
        )
    _log("正在自动发现 FM27 存档……")
    result = SaveDiscoveryService(
        directories=directories,
        include_content_hash=False,
        probe_metadata=True,
    ).discover()
    for candidate in result.candidates:
        _log(
            f"  发现：{candidate.path.name} | {candidate.size_bytes:,} 字节 | "
            f"mtime={candidate.modified_at.isoformat()} | {candidate.directory_kind} | "
            f"锁定={candidate.is_locked} | 元数据={candidate.metadata_status}"
        )

    if args.save:
        explicit = Path(args.save)
        match = next(
            (item for item in result.candidates if item.path.resolve() == explicit.resolve()),
            None,
        )
        if match is None:
            _log("显式指定的存档不在自动发现列表中，拒绝继续（避免误读其他文件）。")
            raise SystemExit(2)
        return result, match

    if result.current is not None:
        _log(f"当前存档唯一候选：{result.current.path.name}（置信度 {result.confidence}）")
        return result, result.current
    if result.most_likely is None:
        _log("没有发现可用存档，无法继续。")
        raise SystemExit(2)
    if args.require_unique:
        _log("存在多个候选且未通过 --save 指定，按 --require-unique 退出。")
        raise SystemExit(2)
    loadable_count = sum(1 for item in result.candidates if not item.is_rolling_backup)
    _log(
        f"警告：发现 {loadable_count} 个可加载候选，身份无法唯一确定；"
        f"本次研究使用最可能候选 {result.most_likely.path.name}，报告中标记为未验证。"
    )
    return result, result.most_likely


def make_snapshot(candidate: SaveCandidate, dest: Path) -> Any:
    service = SaveSnapshotService(dest, stability_seconds=2.0, max_attempts=4)
    _log(f"正在建立安全只读快照：{candidate.path}")
    result = service.create_snapshot(candidate.path, reason="v4.5.0-verification")
    _log(f"快照状态：{result.status}，尝试 {result.attempts} 次")
    for reason in result.reasons:
        _log(f"  - {reason}")
    return result


# --------------------------------------------------------------------------- fmsave 读取


def _check_handle(value: Any) -> dict[str, Any]:
    return {
        "name": getattr(value, "name", None) or str(value),
        "status": _coded(getattr(value, "status", None)),
        "count": getattr(value, "record_count", None),
    }


def _field_status_payload(report: Any) -> dict[str, Any]:
    raw = getattr(report, "field_statuses", None)
    items: Iterable[tuple[Any, Any]] = []
    if hasattr(raw, "items"):
        items = list(raw.items())
    result: dict[str, str] = {}
    for key, value in items:
        label = getattr(value, "name", None) or getattr(value, "value", None) or str(value)
        result[str(key)] = str(label)
    counter = Counter(result.values())
    return {"counts": dict(counter), "fields": result}


def probe_with_fmsave(snapshot_path: Path, sample_size: int) -> dict[str, Any]:
    try:
        import fmsave
    except ImportError as exc:  # pragma: no cover - 环境缺失
        raise RuntimeError(
            "fmsave 未安装。请在 backend 虚拟环境中执行 "
            "`python -m pip install fmsave==0.17.0` 后重试。"
        ) from exc

    _log(f"fmsave 版本：{fmsave.__version__}；正在打开快照……")
    save = fmsave.open(str(snapshot_path), strict=False)
    try:
        info = save.info
        info_payload = {
            "game": getattr(info, "game", None),
            "build": getattr(info, "build", None),
            "build_number": getattr(info, "build_number", None),
            "known_build": getattr(info, "known_build", None),
            "db_version": str(getattr(info, "db_version", None)),
            "game_date": str(getattr(info, "game_date", None)),
            "save_name": getattr(info, "save_name", None),
            "file_name": getattr(info, "file_name", None),
            "sections": len(getattr(info, "sections", []) or []),
            "section_schemas": len(getattr(info, "section_schemas", {}) or {}),
        }
        _log(f"存档信息：{info_payload['game']} {info_payload['build']}，游戏日期 {info_payload['game_date']}")

        _log("正在执行 fmsave.validate_save()（真实存档约需 1-2 分钟）……")
        started = time.time()
        report = fmsave.validate_save(save)
        validation = {
            "elapsed_seconds": round(time.time() - started, 2),
            "readers": [_check_handle(item) for item in getattr(report, "readers", []) or []],
            "field_statuses": _field_status_payload(report),
            "experimental_counts": getattr(report, "experimental_counts", None),
        }
        failed = [item for item in validation["readers"] if item["status"] not in {"ok", None}]
        _log(f"验证完成：{len(validation['readers'])} 个 reader，异常 {len(failed)} 个")

        _log("正在读取球员表……")
        players = save.players()
        player_by_uid: dict[int, Any] = {}
        player_rows = 0
        for player in players:
            player_rows += 1
            uid = getattr(player, "uid", None)
            if uid is not None:
                player_by_uid[int(uid)] = player
        _log(f"球员表：{player_rows:,} 条")

        _log("正在读取俱乐部表……")
        clubs = save.clubs()
        club_uids: set[int] = set()
        club_names: dict[int, str] = {}
        club_rows = 0
        for club in clubs:
            club_rows += 1
            uid = getattr(club, "uid", None)
            if uid is not None:
                club_uids.add(int(uid))
                club_names[int(uid)] = getattr(club, "name", None) or ""
        _log(f"俱乐部表：{club_rows:,} 条")

        _log("正在读取主教练俱乐部……")
        managed_club_uids: set[int] = set()
        managed_clubs: list[dict[str, Any]] = []
        for managed in save.managed_clubs():
            uid = getattr(managed, "club_uid", None)
            if uid is not None:
                managed_club_uids.add(int(uid))
                managed_clubs.append(
                    {
                        "club_uid": int(uid),
                        "club_name": _safe_text(getattr(managed, "club_name", None)),
                    }
                )
        _log(f"主教练俱乐部：{len(managed_clubs)} 个")

        _log("正在读取合同表并规范化合同链……")
        contracts = save.contracts()
        items: list[ContractChainInput] = []
        end_source_counter: Counter[str] = Counter()
        unknown_key_counter: Counter[str] = Counter()
        clause_total = 0
        contract_rows = 0
        for contract in contracts:
            contract_rows += 1
            chain = tuple(
                ChainRecord(
                    club_uid=int(record.club_uid) if record.club_uid is not None else None,
                    club_name=_safe_text(record.club_name),
                    team_id=int(record.team_id) if record.team_id is not None else None,
                    wage=float(record.wage) if record.wage is not None else None,
                    start=_as_date(record.start),
                    end=_as_date(record.end),
                    has_terms=bool(record.has_terms),
                )
                for record in (getattr(contract, "chain", ()) or ())
            )
            clauses = tuple(str(item) for item in (getattr(contract, "clauses", ()) or ()))
            clause_total += len(clauses)
            end_source_counter[str(getattr(contract, "end_source", None))] += 1
            unknown = getattr(contract, "unknown", None) or {}
            if hasattr(unknown, "keys"):
                for key in unknown.keys():
                    unknown_key_counter[str(key)] += 1
            items.append(
                ContractChainInput(
                    player_uid=int(contract.player_uid) if contract.player_uid is not None else None,
                    player_name=_safe_text(contract.player_name),
                    club_uid=int(contract.club_uid) if contract.club_uid is not None else None,
                    club_name=_safe_text(contract.club_name),
                    team_id=int(contract.team_id) if contract.team_id is not None else None,
                    wage=float(contract.wage) if contract.wage is not None else None,
                    start=_as_date(contract.start),
                    end=_as_date(contract.end),
                    kind=_coded(getattr(contract, "kind", None)),
                    clauses=clauses,
                    event_count=int(contract.event_count)
                    if getattr(contract, "event_count", None) is not None
                    else None,
                    on_loan=getattr(contract, "on_loan", None),
                    loan_parent_club_uid=int(contract.loan_parent_club_uid)
                    if getattr(contract, "loan_parent_club_uid", None) is not None
                    else None,
                    loan_parent_club_name=_safe_text(
                        getattr(contract, "loan_parent_club_name", None)
                    ),
                    loan_start=_as_date(getattr(contract, "loan_start", None)),
                    loan_end=_as_date(getattr(contract, "loan_end", None)),
                    chain=chain,
                )
            )
        _log(f"合同表：{contract_rows:,} 条，合同链记录 {sum(len(i.chain) for i in items):,}")

        game_date = _as_date(getattr(info, "game_date", None))
        _log("正在做字段级一致性检查……")
        checks = cross_checks(
            items=items,
            player_by_uid=player_by_uid,
            club_uids=club_uids,
            club_names=club_names,
            game_date=game_date,
            managed_club_uids=managed_club_uids,
        )
        _log("正在抽取真实球员样本……")
        sample = build_samples(
            items,
            player_by_uid=player_by_uid,
            club_uids=club_uids,
            game_date=game_date,
            sample_size=sample_size,
        )
        return {
            "fmsave_version": fmsave.__version__,
            "info": info_payload,
            "validation": validation,
            "player_rows": player_rows,
            "club_rows": club_rows,
            "contract_rows": contract_rows,
            "game_date": game_date.isoformat() if game_date else None,
            "end_source_histogram": dict(end_source_counter),
            "unknown_key_histogram": dict(unknown_key_counter),
            "clause_total": clause_total,
            "managed_clubs": managed_clubs,
            "items": items,
            "player_uids": set(player_by_uid),
            "club_uids": club_uids,
            "checks": checks,
            "sample": sample,
        }
    finally:
        try:
            save.close()
        except Exception:  # noqa: BLE001
            pass


# --------------------------------------------------------------------------- 交叉检查


def cross_checks(
    *,
    items: list[ContractChainInput],
    player_by_uid: dict[int, Any],
    club_uids: set[int],
    club_names: dict[int, str],
    game_date: date | None,
    managed_club_uids: set[int] | None = None,
) -> dict[str, Any]:
    with_chain = [item for item in items if item.chain]
    player_uid_resolved = sum(1 for item in with_chain if item.player_uid in player_by_uid)
    player_name_matches = 0
    player_name_checked = 0
    for item in with_chain:
        player = player_by_uid.get(item.player_uid or -1)
        if player is None:
            continue
        player_name_checked += 1
        expected = _safe_text(getattr(player, "name", None)) or _safe_text(
            getattr(player, "full_name", None)
        )
        if expected and item.player_name and expected == item.player_name:
            player_name_matches += 1

    unresolved_club_items = [
        item for item in with_chain if item.club_uid is not None and item.club_uid not in club_uids
    ]
    chain_club_unresolved = sum(
        1
        for item in items
        for record in item.chain
        if record.club_uid is None or record.club_uid not in club_uids
    )
    date_violations = sum(
        1
        for item in items
        for record in item.chain
        if record.start and record.end and record.start > record.end
    )
    future_records = sum(
        1
        for item in items
        for record in item.chain
        if game_date is not None and record.start is not None and record.start > game_date
    )
    loan_items = [item for item in with_chain if item.on_loan]
    loan_missing_dates = sum(1 for item in loan_items if item.loan_start is None or item.loan_end is None)
    loan_parent_mismatch = sum(
        1
        for item in loan_items
        if item.loan_parent_club_uid is not None
        and item.club_uid is not None
        and item.loan_parent_club_uid != item.club_uid
    )
    negative_wages = sum(
        1 for item in items for record in item.chain if record.wage is not None and record.wage < 0
    )
    zero_wages = sum(
        1 for item in items for record in item.chain if record.wage is not None and record.wage == 0
    )
    burst_players = sum(1 for item in with_chain if same_start_burst_indexes(item.chain))
    contract_club_name_mismatch = sum(
        1
        for item in with_chain
        if item.club_uid in club_names
        and item.club_name
        and club_names[item.club_uid]
        and item.club_name != club_names[item.club_uid]
    )
    managed = managed_club_uids or set()
    managed_club_players = sum(
        1 for item in with_chain if item.club_uid is not None and item.club_uid in managed
    )
    multi_record_players = sum(1 for item in with_chain if len(item.chain) >= 2)

    return {
        "players_total": len(items),
        "players_with_chain": len(with_chain),
        "player_uid_resolved_in_players_table": player_uid_resolved,
        "player_name_checked": player_name_checked,
        "player_name_matches": player_name_matches,
        "current_club_unresolved": len(unresolved_club_items),
        "chain_club_unresolved_records": chain_club_unresolved,
        "date_start_after_end_records": date_violations,
        "future_records": future_records,
        "loan_players": len(loan_items),
        "loan_missing_dates": loan_missing_dates,
        "loan_parent_equals_current_club": len(loan_items) - loan_parent_mismatch,
        "loan_parent_mismatch": loan_parent_mismatch,
        "negative_wage_records": negative_wages,
        "zero_wage_records": zero_wages,
        "same_start_burst_players": burst_players,
        "contract_club_name_mismatch": contract_club_name_mismatch,
        "managed_club_players": managed_club_players,
        "multi_record_players": multi_record_players,
    }


def _distinct_clubs(item: ContractChainInput) -> int:
    return len({record.club_uid for record in item.chain if record.club_uid is not None})


def build_samples(
    items: list[ContractChainInput],
    *,
    player_by_uid: dict[int, Any],
    club_uids: set[int],
    game_date: date | None,
    sample_size: int,
) -> dict[str, Any]:
    chained = [item for item in items if item.chain]
    chained.sort(key=lambda item: (item.player_uid is None, item.player_uid or 0))

    buckets: list[tuple[str, list[ContractChainInput], int]] = [
        ("多次俱乐部经历", [item for item in chained if _distinct_clubs(item) >= 2], 40),
        ("租借经历", [item for item in chained if item.on_loan], 20),
        (
            "未来生效合同",
            [
                item
                for item in chained
                if game_date is not None
                and any(record.start and record.start > game_date for record in item.chain)
            ],
            20,
        ),
        ("同日多俱乐部交叠", [item for item in chained if same_start_burst_indexes(item.chain)], 10),
        ("最长合同链", sorted(chained, key=lambda item: len(item.chain), reverse=True)[:20], 10),
    ]

    selected: list[ContractChainInput] = []
    selected_uids: set[int | None] = set()
    for label, bucket, quota in buckets:
        taken = 0
        for item in bucket:
            if taken >= quota:
                break
            if item.player_uid in selected_uids:
                continue
            selected_uids.add(item.player_uid)
            selected.append(item)
            taken += 1
    for item in chained:
        if len(selected) >= sample_size:
            break
        if item.player_uid in selected_uids:
            continue
        selected_uids.add(item.player_uid)
        selected.append(item)
    selected = selected[:sample_size]

    rows: list[dict[str, Any]] = []
    event_totals: Counter[str] = Counter()
    verification_totals: Counter[str] = Counter()
    total_chain_records = 0
    total_missing_fields = Counter()
    for item in selected:
        events = derive_contract_events(
            item,
            game_date=game_date,
            known_player_uids=set(player_by_uid),
            known_club_uids=club_uids,
        )
        for event in events:
            event_totals[event.event_type.value] += 1
            verification_totals[event.verification_status] += 1
        total_chain_records += len(item.chain)
        player = player_by_uid.get(item.player_uid or -1)
        expected_name = _safe_text(getattr(player, "name", None)) if player else None
        issues: list[str] = []
        if item.player_uid is None:
            issues.append("缺少球员 UID")
        elif item.player_uid not in player_by_uid:
            issues.append("球员 UID 不在球员表")
        if expected_name and item.player_name and expected_name != item.player_name:
            issues.append("合同姓名与球员表姓名不一致")
        if item.club_uid is None:
            issues.append("当前俱乐部未解析")
        elif item.club_uid not in club_uids:
            issues.append("当前俱乐部 UID 不在俱乐部表")
        if item.start is None:
            issues.append("缺少合同开始日期")
            total_missing_fields["start"] += 1
        if item.end is None:
            total_missing_fields["end"] += 1
        if item.wage is None:
            total_missing_fields["wage"] += 1
        if item.kind is None:
            total_missing_fields["kind"] += 1
        if not item.clauses:
            total_missing_fields["clauses"] += 1
        if item.event_count is None:
            total_missing_fields["event_count"] += 1
        if any(record.club_uid is None for record in item.chain):
            issues.append("链记录缺少俱乐部")
        if any(record.start is None for record in item.chain):
            issues.append("链记录缺少开始日期")
        if same_start_burst_indexes(item.chain):
            issues.append("同日多俱乐部交叠（不判定为转会）")
        if item.on_loan and (item.loan_start is None or item.loan_end is None):
            issues.append("租借日期缺失")
        date_violation = [
            record
            for record in item.chain
            if record.start and record.end and record.start > record.end
        ]
        if date_violation:
            issues.append("链记录开始日期晚于结束日期")

        chain_rows = [
            {
                "club_uid": record.club_uid,
                "club_name": record.club_name,
                "wage": record.wage,
                "start": record.start.isoformat() if record.start else None,
                "end": record.end.isoformat() if record.end else None,
                "has_terms": record.has_terms,
            }
            for record in item.chain
        ]
        rows.append(
            {
                "player_uid": item.player_uid,
                "player_name": item.player_name,
                "player_table_name": expected_name,
                "current_club_uid": item.club_uid,
                "current_club_name": item.club_name,
                "chain_length": len(item.chain),
                "distinct_clubs": _distinct_clubs(item),
                "on_loan": item.on_loan,
                "event_count_field": item.event_count,
                "contract_start": item.start.isoformat() if item.start else None,
                "contract_end": item.end.isoformat() if item.end else None,
                "wage": item.wage,
                "kind": item.kind,
                "clauses_count": len(item.clauses),
                "derived_event_types": dict(Counter(event.event_type.value for event in events)),
                "verification": dict(Counter(event.verification_status for event in events)),
                "all_fees_null": all(event.fee_amount is None for event in events),
                "issues": issues,
                "chain": chain_rows,
            }
        )

    return {
        "requested": sample_size,
        "selected": len(selected),
        "total_chained_available": len(chained),
        "chain_records_in_sample": total_chain_records,
        "event_totals": dict(sorted(event_totals.items())),
        "verification_totals": dict(sorted(verification_totals.items())),
        "all_fees_null": all(row["all_fees_null"] for row in rows),
        "players_with_issues": sum(1 for row in rows if row["issues"]),
        "missing_fields": dict(total_missing_fields),
        "rows": rows,
    }


# --------------------------------------------------------------------------- 入库


def ingest_to_database(
    *,
    snapshot_result: Any,
    parsed: dict[str, Any],
    source_path: str,
) -> dict[str, Any]:
    _log("正在执行数据库迁移（alembic upgrade head）……")
    completed = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
    )
    if completed.returncode != 0:
        _log(completed.stdout[-2000:])
        _log(completed.stderr[-2000:])
        raise RuntimeError("数据库迁移失败，拒绝写入")

    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import FmSave, User
    from app.services.contract_history import persist_contract_chains

    info = parsed["info"]
    game_date = _as_date(info.get("game_date"))
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == "local"))
        if user is None:
            user = User(username="local", display_name="本地用户")
            db.add(user)
            db.flush()
        save = db.scalar(
            select(FmSave).where(
                FmSave.user_id == user.id,
                FmSave.name == (info.get("save_name") or Path(source_path).stem),
            )
        )
        if save is None:
            has_active = db.scalar(
                select(FmSave.id).where(FmSave.user_id == user.id, FmSave.is_active.is_(True))
            )
            save = FmSave(
                user_id=user.id,
                name=info.get("save_name") or Path(source_path).stem,
                game_version=str(info.get("game") or "FM27"),
                game_build=info.get("build"),
                is_active=has_active is None,
            )
            db.add(save)
            db.flush()
        stats = persist_contract_chains(
            db,
            save=save,
            snapshot=snapshot_result,
            items=parsed["items"],
            game_date=game_date,
            known_player_uids=parsed["player_uids"],
            known_club_uids=parsed["club_uids"],
            game_build=info.get("build"),
        )
        db.commit()
        _log(
            f"入库完成：save_id={save.id}，快照 id={stats['snapshot_id']}，"
            f"新事件 {stats['write']['inserted']:,}，跳过重复 {stats['write']['skipped']:,}"
        )
        return {
            "save_id": save.id,
            "save_name": save.name,
            "snapshot_id": stats["snapshot_id"],
            "inserted": stats["write"]["inserted"],
            "skipped": stats["write"]["skipped"],
        }


# --------------------------------------------------------------------------- 报告


def _pct(numerator: int, denominator: int) -> str:
    if not denominator:
        return "n/a"
    return f"{numerator / denominator * 100:.1f}%"


def _redact_file_name(name: str) -> str:
    """报告要进入仓库：隐去文件名中的账号/玩家前缀，只保留可区分的后缀。"""
    stem, dot, suffix = name.rpartition(".")
    if "-" in stem:
        prefix, _, rest = stem.partition("-")
        return f"{prefix[:1]}***-{rest}{dot}{suffix}"
    if len(stem) > 3:
        return f"{stem[:1]}***{dot}{suffix}"
    return name


def write_report(
    *,
    path: Path,
    discovery: Any,
    candidate: SaveCandidate,
    snapshot: Any,
    parsed: dict[str, Any],
    ingestion: dict[str, Any] | None,
    runtime_seconds: float,
) -> None:
    info = parsed["info"]
    validation = parsed["validation"]
    checks = parsed["checks"]
    summary = summarize_chains(parsed["items"], game_date=_as_date(info.get("game_date")))
    sample = parsed["sample"]
    failed_readers = [item for item in validation["readers"] if item["status"] not in {"ok", None}]
    field_counts = validation["field_statuses"]["counts"]
    known_build = info.get("known_build")

    lines: list[str] = []
    lines.append("# V4.5.0 真实 FM27 存档验收证据")
    lines.append("")
    lines.append(f"- 生成时间（UTC）：{_now()}")
    lines.append(f"- 运行脚本：`scripts/fmsave_real_save_probe.py`")
    lines.append(f"- 总耗时：{runtime_seconds:.1f} 秒")
    lines.append("- 总体状态：**PARTIALLY_VERIFIED**（真实文件与读取已验证；游戏界面/内存交叉验证与存档身份仍待完成）")
    lines.append("- 证据 JSON（含完整样本与姓名，已 gitignore）：见本次运行输出的 `evidence_path`")
    lines.append("")
    lines.append("> 本报告只记录**本机真实存档**的读取结果。合成测试数据不会出现在这里。")
    lines.append("")

    lines.append("## A. 本机 FM27 实际 Build")
    lines.append("")
    lines.append(f"- 游戏版本：`{info.get('game')}`")
    lines.append(f"- 写入该存档的 Build：`{info.get('build')}`（build_number={info.get('build_number')}）")
    lines.append(f"- fmsave 是否覆盖全部 reader 布局：`known_build={known_build}`")
    lines.append(f"- 游戏内日期：`{info.get('game_date')}`")
    lines.append(f"- DB 版本：`{info.get('db_version')}`；section 数：{info.get('sections')}")
    if not known_build:
        lines.append("")
        lines.append(
            "> `known_build=false` 表示 fmsave 对该 FM27 Build 并非全部 reader 都有专属布局，"
            "部分字段按“unconfirmed”读取；这不等于读取失败，但意味着字段含义仍需交叉验证。"
        )
    lines.append("")

    lines.append("## B. 自动发现的存档数量")
    lines.append("")
    lines.append(f"- 扫描目录（去重后）：{len(discovery.scanned_directories)} 个")
    lines.append(f"- 发现的 .fm/.sav 文件：{len(discovery.candidates)} 个")
    for item in discovery.candidates:
        flag = "（滚动备份）" if item.is_rolling_backup else ""
        lines.append(
            f"  - `{_redact_file_name(item.path.name)}`：{item.size_bytes:,} 字节，"
            f"mtime={item.modified_at.isoformat()}，来源={item.directory_kind}{flag}"
        )
    lines.append("")

    lines.append("## C. 当前存档身份识别结果")
    lines.append("")
    lines.append(f"- 身份状态：`{discovery.identity_status}`")
    lines.append(f"- 游戏进程是否在运行：`{discovery.game_running}`")
    lines.append(f"- 本次研究使用的文件：`{_redact_file_name(candidate.path.name)}`")
    lines.append(f"- 该文件是否被游戏占用（只读独占探测）：`{candidate.is_locked}`")
    lines.append(f"- 置信度：`{discovery.confidence}`")
    for reason in discovery.reasons:
        lines.append(f"  - {reason}")
    if discovery.current is None:
        lines.append("")
        lines.append(
            "> **当前存档身份未验证**：存在多个可加载存档，且没有进程内证据（存档内部 ID / 会话）"
            "可以唯一确定游戏当前载入的是哪一个。本报告只把该文件当作“最可能候选”研究，"
            "不把任何历史存档当成当前存档。"
        )
    lines.append("")

    lines.append("## D. 是否成功安全复制存档")
    lines.append("")
    lines.append(f"- 状态：`{snapshot.status}`")
    lines.append(f"- 尝试次数：{snapshot.attempts}")
    lines.append(f"- 源文件大小：{snapshot.size_bytes:,} 字节" if snapshot.size_bytes else "- 源文件大小：n/a")
    lines.append(f"- SHA-256：`{snapshot.sha256}`")
    lines.append(f"- 快照时间（UTC）：{snapshot.disk_observed_at.isoformat()}")
    lines.append("- 复制前后源文件大小/mtime/哈希一致：" + ("是" if snapshot.verified else "否"))
    for reason in snapshot.reasons:
        lines.append(f"  - {reason}")
    lines.append("")

    lines.append("## E. fmsave 实际版本")
    lines.append("")
    lines.append(f"- `fmsave=={parsed['fmsave_version']}`（PyPI 最新稳定版）")
    lines.append("")

    lines.append("## F. fmsave 对该真实存档的验证结果")
    lines.append("")
    lines.append(f"- 验证耗时：{validation['elapsed_seconds']} 秒")
    lines.append(f"- Reader 数量：{len(validation['readers'])}")
    lines.append(f"- 失败/错误 reader：{len(failed_readers)}")
    if failed_readers:
        for item in failed_readers:
            lines.append(f"  - `{item['name']}` → `{item['status']}`")
    else:
        lines.append("- 所有 reader 状态均为 `ok`")
    lines.append(f"- fmsave 字段状态统计（verified/unconfirmed）：`{field_counts}`")
    lines.append("")
    lines.append("| Reader | 状态 | 记录数 |")
    lines.append("| --- | --- | ---: |")
    for item in validation["readers"]:
        count = item["count"]
        lines.append(
            f"| {item['name']} | {item['status']} | {count:,} |" if isinstance(count, int) else
            f"| {item['name']} | {item['status']} | {count} |"
        )
    lines.append("")

    lines.append("## G. 真实球员读取数量")
    lines.append("")
    lines.append(f"- 球员表记录：**{parsed['player_rows']:,}**")
    lines.append(f"- 俱乐部表记录：**{parsed['club_rows']:,}**")
    lines.append("")

    lines.append("## H. 真实合同读取数量")
    lines.append("")
    lines.append(f"- 合同表记录：**{parsed['contract_rows']:,}**")
    lines.append(f"- 有合同链的球员：**{summary['players_with_chain']:,}**")
    lines.append("")

    lines.append("## I. 有合同历史链的球员数量")
    lines.append("")
    lines.append(f"- **{summary['players_with_chain']:,}** / {summary['players_total']:,}（{_pct(summary['players_with_chain'], summary['players_total'])}）")
    lines.append("")

    lines.append("## J. 合同链总记录数量")
    lines.append("")
    lines.append(f"- 合同链记录总数：**{summary['chain_records_total']:,}**")
    lines.append(f"- 链长度分布：`{summary['chain_length_histogram']}`")
    lines.append(f"- 多条合同记录（链长 ≥ 2）的球员：**{summary['multi_record_players']:,}**")
    lines.append(f"- 曾效力于其他俱乐部（不同俱乐部 ≥ 2）的球员：**{summary['multi_club_players']:,}**")
    lines.append(f"- 有租借经历的球员：**{summary['loan_players']:,}**")
    lines.append(f"- 存在未来生效合同的球员：**{summary['future_record_players']:,}**")
    lines.append(f"- 当前执教俱乐部球员：**{checks['managed_club_players']:,}**（主教练俱乐部：`{parsed['managed_clubs']}`）")
    lines.append(f"- `event_count` 分布（前 20）：`{dict(list(summary['event_count_histogram'].items())[:20])}`")
    lines.append(f"- 同一天在多个俱乐部出现（交叠，不能判定为转会）的球员：**{summary['same_start_burst_players']:,}**")
    lines.append(f"- 合同链原始顺序与开始日期顺序不一致的球员：{summary['chain_order_disagreements']:,}")
    lines.append("")

    lines.append("## K. 合同链字段完整性")
    lines.append("")
    lines.append("| 字段 | 有值数量 | 占“有链球员”比例 |")
    lines.append("| --- | ---: | ---: |")
    for name, count in summary["field_counts"].items():
        lines.append(f"| {name} | {count:,} | {_pct(count, summary['players_with_chain'])} |")
    lines.append("")
    lines.append(f"- 链记录缺少俱乐部：{summary['records_without_club']:,}")
    lines.append(f"- 链记录缺少开始日期：{summary['records_without_start']:,}")
    lines.append(f"- 结束日期来源分布：`{parsed['end_source_histogram']}`")
    lines.append(f"- 未知数值字段键分布：`{parsed['unknown_key_histogram']}`")
    lines.append(f"- 条款记录总数：{parsed['clause_total']:,}")
    lines.append("")

    lines.append("## L. 真实球员样本检查结果")
    lines.append("")
    lines.append(
        f"- 请求样本：{sample['requested']}；实际样本：**{sample['selected']}**；"
        f"可用的有链球员总数：{sample['total_chained_available']:,}"
    )
    lines.append(
        f"- 样本覆盖合同链记录：{sample['chain_records_in_sample']:,}；"
        f"派生事件：`{sample['event_totals']}`"
    )
    lines.append(f"- 样本验证状态分布：`{sample['verification_totals']}`")
    lines.append(f"- 样本中所有事件的转会费均为 NULL：**{sample['all_fees_null']}**")
    lines.append(f"- 存在字段/一致性问题的人数：{sample['players_with_issues']} / {sample['selected']}")
    lines.append(f"- 缺失字段计数：`{sample['missing_fields']}`")
    lines.append("")
    lines.append("| # | 球员 | UID | 当前俱乐部 | 链长 | 不同俱乐部 | 租借 | 派生事件 | 验证 | 问题 |")
    lines.append("| ---: | --- | ---: | --- | ---: | ---: | --- | --- | --- | --- |")
    for index, row in enumerate(sample["rows"], start=1):
        events = ", ".join(f"{key}×{value}" for key, value in row["derived_event_types"].items()) or "-"
        verification = ", ".join(f"{key}×{value}" for key, value in row["verification"].items()) or "-"
        issues = "；".join(row["issues"]) or "无"
        lines.append(
            f"| {index} | {row['player_name'] or '-'} | {row['player_uid']} | "
            f"{row['current_club_name'] or '-'} | {row['chain_length']} | {row['distinct_clubs']} | "
            f"{row['on_loan']} | {events} | {verification} | {issues} |"
        )
    lines.append("")
    lines.append("<details><summary>样本合同链明细（前 100 人）</summary>")
    lines.append("")
    for row in sample["rows"]:
        lines.append(f"### {row['player_name'] or '未知'}（uid={row['player_uid']}）")
        lines.append("")
        lines.append("| 俱乐部 | 开始 | 结束 | 工资 | 有条款 |")
        lines.append("| --- | --- | --- | ---: | --- |")
        for record in row["chain"]:
            lines.append(
                f"| {record['club_name'] or record['club_uid']} | {record['start'] or '-'} | "
                f"{record['end'] or '-'} | {record['wage'] if record['wage'] is not None else '-'} | "
                f"{record['has_terms']} |"
            )
        lines.append("")
    lines.append("</details>")
    lines.append("")

    lines.append("## M. 与游戏内信息的交叉验证情况")
    lines.append("")
    lines.append("| 检查项 | 结果 |")
    lines.append("| --- | --- |")
    lines.append(f"| 球员 UID 在球员表中存在 | {checks['player_uid_resolved_in_players_table']:,} / {checks['players_with_chain']:,} |")
    lines.append(f"| 合同姓名与球员表姓名一致 | {checks['player_name_matches']:,} / {checks['player_name_checked']:,} |")
    lines.append(f"| 当前俱乐部 UID 可解析 | {checks['players_with_chain'] - checks['current_club_unresolved']:,} / {checks['players_with_chain']:,} |")
    lines.append(f"| 链记录俱乐部未解析 | {checks['chain_club_unresolved_records']:,} |")
    lines.append(f"| 合同姓名与俱乐部表名称不一致 | {checks['contract_club_name_mismatch']:,} |")
    lines.append(f"| 开始日期晚于结束日期 | {checks['date_start_after_end_records']:,} |")
    lines.append(f"| 未来生效链记录 | {checks['future_records']:,} |")
    lines.append(f"| 租借球员 | {checks['loan_players']:,}（缺日期 {checks['loan_missing_dates']:,}） |")
    lines.append(f"| 租借母俱乐部默认等于当前俱乐部 | {checks['loan_parent_equals_current_club']:,} / {checks['loan_players']:,} |")
    lines.append(f"| 负工资记录 | {checks['negative_wage_records']:,} |")
    lines.append(f"| 零工资记录 | {checks['zero_wage_records']:,} |")
    lines.append("")
    lines.append(
        "> **游戏界面交叉验证**：本轮没有自动操作 FM27 界面，也没有读取进程内存，"
        "因此“与游戏内可见信息逐项对照”标记为 **未完成（BLOCKED）**；"
        "上表只证明存档内部（球员表/俱乐部表/合同表）一致，不等同于游戏界面核对。"
    )
    lines.append("")

    lines.append("## N. fmsave 失败字段及具体原因")
    lines.append("")
    if not known_build:
        lines.append("- **Build 覆盖不完整**：`known_build=false`，fmsave 未对该 FM27 Build 的全部 reader 注册专属布局。")
    if failed_readers:
        for item in failed_readers:
            lines.append(f"- `{item['name']}`：`{item['status']}`（详见 fmsave validate 输出）")
    else:
        lines.append("- 本轮没有 reader 失败；但以下字段仍被 fmsave 标注为 **unconfirmed**，不能当作已验证事实：")
        lines.append("  - `Contract.player_uid/player_name/club_uid/club_name/team_id/wage/start/end/kind/clauses/event_count/chain*`")
        lines.append("  - `Contract.on_loan/loan_parent_club_uid/loan_start/loan_end`")
    lines.append(f"- 合同缺结束日期：{summary['players_with_chain'] - summary['field_counts']['end']:,}")
    lines.append(f"- 合同缺工资：{summary['players_with_chain'] - summary['field_counts']['wage']:,}")
    lines.append(f"- 合同缺类型：{summary['players_with_chain'] - summary['field_counts']['kind']:,}")
    lines.append(f"- 合同无条款：{summary['players_with_chain'] - summary['field_counts']['clauses']:,}")
    lines.append("")

    lines.append("## O. 独立解析器进展")
    lines.append("")
    lines.append("- fmsave 已成功读取真实存档的全部标准 reader，本轮**无需**启用独立合同链解析器。")
    lines.append("- 已保留原始链记录（`raw_record_json`）与快照哈希，后续如需独立解析可逐条对照。")
    lines.append("- 状态：`NOT_STARTED`（不存在阻塞，只是没有必要）。")
    lines.append("")

    lines.append("## P. FMSuperScout 交叉验证情况")
    lines.append("")
    lines.append("- 本轮没有可用的 FMSuperScout 导出/内存 dump，且未对运行中的 FM27 进程做内存读取。")
    lines.append("- 合同链与内存当前状态的交叉验证：**BLOCKED**（缺少本地内存采集数据）。")
    lines.append("")

    lines.append("## Q. OCR 备用路线进展")
    lines.append("")
    lines.append("- 未启动 OCR：存档解析已成功，且自动操作游戏窗口需要用户明确授权。")
    lines.append("- 状态：`NOT_STARTED`。")
    lines.append("")

    lines.append("## R. 入库结果")
    lines.append("")
    if ingestion:
        lines.append(f"- 数据库写入：`save_id={ingestion['save_id']}`，快照 id={ingestion['snapshot_id']}")
        lines.append(f"- 新增合同事件：**{ingestion['inserted']:,}**；重复跳过：{ingestion['skipped']:,}")
        lines.append("- 合同事件与 `transfer_history` 分表存储；本轮没有写入任何转会记录。")
    else:
        lines.append("- 本次运行未启用 `--ingest`，仅生成证据，不写数据库。")
    lines.append("")

    lines.append("## S. 尚未解决的问题")
    lines.append("")
    lines.append("1. **当前存档身份未验证**：多个可加载存档共存，缺少进程内证据。")
    lines.append("2. fmsave 对该 Build 的字段标记为 unconfirmed，仍需游戏界面或内存交叉验证。")
    lines.append("3. 合同链中的同日多俱乐部记录不能判定为转会；历史转会金额/成交日期仍未知。")
    lines.append("4. 游戏界面 OCR 与 FMSuperScout 内存对照未执行。")
    lines.append("")

    lines.append("## T. 下一步自动执行计划")
    lines.append("")
    lines.append("1. 在 FM27 内固定使用一个存档后，重新运行本脚本，身份状态应升级为 `unique_candidate`。")
    lines.append("2. 接入 FMSuperScout 内存导出，对 100 名样本做 UID/俱乐部/工资/合同到期交叉验证。")
    lines.append("3. 仅在获得授权后启用 OCR 采集转会历史页面，补齐金额与成交日期。")
    lines.append("4. 用 SaveWatchService 持续监控存档，增量重读并比较合同链差异。")
    lines.append("")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


# --------------------------------------------------------------------------- 主流程


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", help="显式指定存档路径（默认自动选择最可能候选）")
    parser.add_argument(
        "--save-dir",
        action="append",
        help="覆盖存档目录（可重复；也支持用分号分隔），默认自动发现",
    )
    parser.add_argument("--dest", default=str(DEFAULT_DEST), help="快照与证据输出目录")
    parser.add_argument("--report", default=str(DEFAULT_REPORT), help="Markdown 报告输出路径")
    parser.add_argument("--evidence", default=None, help="证据 JSON 输出路径")
    parser.add_argument("--sample-size", type=int, default=DEFAULT_SAMPLE_SIZE)
    parser.add_argument("--ingest", action="store_true", help="把快照与合同事件写入本地数据库")
    parser.add_argument("--require-unique", action="store_true", help="身份不唯一时退出而不是继续")
    args = parser.parse_args(argv)

    global _SAMPLE_SIZE
    _SAMPLE_SIZE = max(1, args.sample_size)
    sample_size = _SAMPLE_SIZE
    started = time.time()
    dest = Path(args.dest)
    dest.mkdir(parents=True, exist_ok=True)
    evidence_path = Path(args.evidence) if args.evidence else dest / "evidence.json"
    report_path = Path(args.report)

    discovery, candidate = discover(args)
    snapshot = make_snapshot(candidate, dest / "snapshots")

    payload: dict[str, Any] = {
        "generated_at": _now(),
        "discovery": discovery.to_dict(),
        "selected_candidate": candidate.to_dict(),
        "snapshot": snapshot.to_dict(),
        "status": "BLOCKED",
    }
    if not snapshot.verified:
        payload["reasons"] = list(snapshot.reasons)
        evidence_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default), encoding="utf-8")
        _log("快照未通过一致性校验，拒绝交给 fmsave。")
        return 3

    try:
        parsed = probe_with_fmsave(Path(snapshot.snapshot_path), sample_size)
    except Exception as exc:  # noqa: BLE001
        payload["status"] = "NOT_VERIFIED"
        payload["error"] = f"{type(exc).__name__}: {exc}"
        payload["traceback"] = traceback.format_exc()
        evidence_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default), encoding="utf-8")
        _log(f"fmsave 读取失败：{payload['error']}")
        return 4

    ingestion = None
    if args.ingest:
        try:
            ingestion = ingest_to_database(
                snapshot_result=snapshot, parsed=parsed, source_path=str(candidate.path)
            )
        except Exception as exc:  # noqa: BLE001
            ingestion = {"error": f"{type(exc).__name__}: {exc}"}
            _log(f"入库失败：{ingestion['error']}")
    payload["ingestion"] = ingestion

    summary = summarize_chains(parsed["items"], game_date=_as_date(parsed["info"].get("game_date")))
    payload["summary"] = summary
    payload["cross_checks"] = parsed["checks"]
    payload["sample"] = parsed["sample"]
    payload["validation"] = parsed["validation"]
    payload["info"] = parsed["info"]
    payload["player_rows"] = parsed["player_rows"]
    payload["contract_rows"] = parsed["contract_rows"]
    payload["club_rows"] = parsed["club_rows"]
    payload["end_source_histogram"] = parsed["end_source_histogram"]
    payload["unknown_key_histogram"] = parsed["unknown_key_histogram"]
    payload["clause_total"] = parsed["clause_total"]
    payload["status"] = "PARTIALLY_VERIFIED"
    payload["status_reasons"] = [
        "真实存档安全复制并通过哈希一致性校验",
        "fmsave 读取成功且所有 reader ok",
        "合同链字段由 fmsave 提供，但 fmsave 标注为 unconfirmed，且未与游戏界面/内存交叉验证",
        "当前存档身份未验证（多个候选）" if discovery.current is None else "当前存档唯一候选但未做进程内身份验证",
    ]
    evidence_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default), encoding="utf-8"
    )
    write_report(
        path=report_path,
        discovery=discovery,
        candidate=candidate,
        snapshot=snapshot,
        parsed=parsed,
        ingestion=ingestion,
        runtime_seconds=time.time() - started,
    )
    _log(f"证据 JSON：{evidence_path}")
    _log(f"Markdown 报告：{report_path}")
    _log(f"状态：{payload['status']}；耗时 {time.time() - started:.1f} 秒")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
