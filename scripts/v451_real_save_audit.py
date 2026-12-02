"""V4.5.1 真实存档审计：身份匹配 + 合同字段验证 + 同日交叠审计 + 转会还原。

用法（仓库根目录，使用 backend 虚拟环境）：

    backend\\.venv\\Scripts\\python.exe scripts\\v451_real_save_audit.py

脚本会：

1. 自动发现本机 FM27 存档，读取内部元数据；
2. 用 :class:`RuntimeSaveMatcher` 做多字段匹配（本机没有读取器/内存证据时，
   多候选必须保持 ``AMBIGUOUS``，不擅自选择）；
3. 对“最可能”候选建立只读快照并运行 fmsave（仅在快照上读取）；
4. 抽取真实样本做字段级验证（没有游戏内对照时只能是 PARTIALLY_VERIFIED）；
5. 对同日多俱乐部交叠做专项分类审计；
6. 只用独立证据还原转会；没有证据时转会数量必须为 0；
7. 输出 JSON 证据与 Markdown 报告。

脚本不修改、不删除源存档；未知金额保持 NULL。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
SCRIPTS_DIR = REPO_ROOT / "scripts"
for path in (BACKEND_DIR, SCRIPTS_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from app.services.contract_events import derive_contract_events, summarize_chains  # noqa: E402
from app.services.contract_verification import (  # noqa: E402
    audit_same_start_bursts,
    select_verification_samples,
    summarize_verifications,
    verify_contract_sample,
)
from app.services.save_discovery import SaveDiscoveryService  # noqa: E402
from app.services.save_identity_binding import (  # noqa: E402
    RuntimeSaveMatcher,
    RuntimeSessionIdentity,
    resolve_save_scope,
)
from app.services.save_snapshot import SaveSnapshotService  # noqa: E402
from app.services.transfer_reconstruction import (  # noqa: E402
    HistoricalTransferReconstructionEngine,
)

import fmsave_real_save_probe as probe  # noqa: E402

DEFAULT_DEST = REPO_ROOT / "artifacts" / "v4.5.1" / "real-save"
DEFAULT_REPORT = REPO_ROOT / "docs" / "v4.5.1" / "REAL_SAVE_AUDIT.md"


def _log(message: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}", flush=True)


def _json_default(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, set):
        return sorted(value)
    if hasattr(value, "name"):
        return value.name
    return str(value)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default),
        encoding="utf-8",
    )


def _candidate_rows(discovery: Any) -> list[dict[str, Any]]:
    return [
        {
            "file_name": item.path.name,
            "size_bytes": item.size_bytes,
            "modified_at": item.modified_at.isoformat(),
            "is_rolling_backup": item.is_rolling_backup,
            "is_locked": item.is_locked,
            "metadata_status": item.metadata_status,
            "save_name": item.save_name,
            "build": item.build,
            "game_date": item.game_date,
            "metadata_error": item.metadata_error,
        }
        for item in discovery.candidates
    ]


def run(args: argparse.Namespace) -> dict[str, Any]:
    _log("1/6 自动发现 FM27 存档……")
    discovery = SaveDiscoveryService(
        include_content_hash=False,
        probe_metadata=True,
    ).discover()
    candidates = _candidate_rows(discovery)
    _log(f"发现 {len(candidates)} 个文件，可加载候选状态：{discovery.identity_status}")

    # 本机没有可用的读取器/内存导出：运行时证据必须为空，而不是猜测。
    runtime = RuntimeSessionIdentity(
        available=False,
        source="none",
        observed_at=datetime.now(timezone.utc),
    )
    binding = RuntimeSaveMatcher().match(discovery, runtime)
    _log(f"身份匹配结论：{binding.status}（{binding.confidence}）")
    for reason in binding.reasons:
        _log(f"  - {reason}")

    selected = binding.selected
    if selected is None:
        viable = [item for item in binding.candidates if not item.excluded]
        selected = viable[0] if viable else None
    if selected is None:
        raise SystemExit("没有可用候选存档，无法继续。")
    source = selected.candidate.path
    if args.save:
        explicit = Path(args.save)
        if explicit.resolve() != source.resolve():
            _log(f"按 --save 使用显式存档：{explicit}")
            source = explicit

    _log("2/6 建立安全只读快照……")
    snapshot_service = SaveSnapshotService(
        DEFAULT_DEST / "snapshots", stability_seconds=2.0, max_attempts=4
    )
    snapshot = snapshot_service.create_snapshot(source, reason="v4.5.1-audit")
    _log(f"快照状态：{snapshot.status}，尝试 {snapshot.attempts} 次")
    if not snapshot.verified:
        raise SystemExit("快照未通过一致性校验，拒绝读取。")

    _log("3/6 fmsave 读取真实存档（在快照上，约 1-2 分钟）……")
    payload = probe.probe_with_fmsave(Path(snapshot.snapshot_path), args.sample_size)
    items = payload["items"]
    player_uids = set(payload["player_uids"])
    club_uids = set(payload["club_uids"])
    game_date = date.fromisoformat(payload["game_date"]) if payload.get("game_date") else None
    _log(f"球员 {payload['player_rows']:,}；合同 {payload['contract_rows']:,}；链记录 {sum(len(i.chain) for i in items):,}")

    _log("4/6 字段级验证（无游戏内对照时只能 PARTIALLY_VERIFIED）……")
    selection = select_verification_samples(items, game_date=game_date)
    union: dict[int, Any] = {}
    for group in (
        selection.primary,
        selection.multi_record,
        selection.loans,
        selection.multi_club,
        selection.future_or_special,
    ):
        for item in group:
            union.setdefault(id(item), item)
    verifications = [
        verify_contract_sample(
            item,
            known_player_uids=player_uids,
            known_club_uids=club_uids,
            game_date=game_date,
            save_key=(snapshot.sha256 or "")[:16],
        )
        for item in union.values()
    ]
    field_summary = summarize_verifications(verifications)

    _log("5/6 同日多俱乐部交叠专项审计……")
    burst_audit = audit_same_start_bursts(items, game_date=game_date)
    _log(f"交叠球员 {burst_audit['players_audited']}，分类：{burst_audit['by_category']}")

    _log("6/6 历史转会还原（没有独立交易证据时必须为 0）……")
    contract_events = []
    for item in items:
        if not item.chain:
            continue
        contract_events.extend(
            derive_contract_events(
                item,
                game_date=game_date,
                known_player_uids=player_uids,
                known_club_uids=club_uids,
            )
        )
    reconstruction = HistoricalTransferReconstructionEngine().reconstruct(
        contract_events, evidence=(), game_date=game_date
    )
    chain_summary = summarize_chains(items, game_date=game_date)

    event_types = Counter(event.event_type.value for event in contract_events)
    event_statuses = Counter(event.verification_status for event in contract_events)
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "parser_version": f"fmsave-{payload['fmsave_version']}/v451",
        "environment": {
            "runtime_evidence": "unavailable",
            "reason": "当前执行环境没有 FM27 读取器/内存导出，无法证明游戏内实际载入的存档",
        },
        "discovery": {
            "status": discovery.identity_status,
            "confidence": discovery.confidence,
            "game_running": discovery.game_running,
            "candidates": candidates,
        },
        "identity_binding": binding.to_dict(),
        "save_scope": resolve_save_scope(binding),
        "snapshot": snapshot.to_dict(),
        "source_save": {
            "file_name": source.name,
            "size_bytes": source.stat().st_size if source.exists() else None,
        },
        "fmsave": {
            "version": payload["fmsave_version"],
            "info": payload["info"],
            "validation": payload["validation"],
            "player_rows": payload["player_rows"],
            "club_rows": payload["club_rows"],
            "contract_rows": payload["contract_rows"],
            "game_date": payload["game_date"],
            "managed_clubs": payload["managed_clubs"],
        },
        "chain_summary": chain_summary,
        "sample": {
            "selection": selection.to_dict(),
            "field_summary": field_summary,
            "samples": [sample.to_dict() for sample in verifications],
        },
        "burst_audit": {
            **burst_audit,
            # 报告的 entries 截断，完整数据在 JSON 里；分类计数永远基于全量。
            "entries": burst_audit["entries"][:500],
        },
        "reconstruction": {
            "contract_events_generated": len(contract_events),
            "contract_event_types": dict(sorted(event_types.items())),
            "contract_event_statuses": dict(sorted(event_statuses.items())),
            "contract_events_transfer_like": sum(
                1
                for event in contract_events
                if event.event_type.value in {"TRANSFER_AGREED", "TRANSFER_COMPLETED"}
            ),
            "counts": reconstruction.counts,
            "notes": list(reconstruction.notes),
            "conflicts": list(reconstruction.conflicts)[:20],
        },
        "honesty": {
            "real_data": True,
            "synthetic_data": False,
            "identity_verified": binding.status == "VERIFIED",
            "transfer_evidence": "无独立交易证据；因此历史转会数量为 0，未用合同链冒充转会",
        },
    }
    return result


def _redacted(name: str | None) -> str:
    """报告不展示本机用户名/存档全名；完整名称只保留在 gitignored 的 JSON 证据里。"""
    if not name:
        return "—"
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]
    suffix = Path(name).suffix or ".fm"
    return f"save-{digest}{suffix}"


def write_report(result: dict[str, Any], path: Path) -> None:
    identity = result["identity_binding"]
    fmsave_info = result["fmsave"]
    chain = result["chain_summary"]
    fields = result["sample"]["field_summary"]
    burst = result["burst_audit"]
    reconstruction = result["reconstruction"]["counts"]
    coverage = result["sample"]["selection"]["coverage"]

    lines = [
        "# V4.5.1 真实 FM27 存档审计报告",
        "",
        f"- 生成时间：{result['generated_at']}",
        f"- 解析器：`{result['parser_version']}`",
        f"- fmsave：`{fmsave_info['version']}`；游戏构建：`{fmsave_info['info'].get('build')}`；游戏日期：`{fmsave_info['game_date']}`",
        f"- 源存档：`{_redacted(result['source_save']['file_name'])}`（{result['source_save']['size_bytes']:,} 字节，脚本只读取快照）",
        f"- 快照 SHA-256：`{result['snapshot'].get('sha256')}`",
        "",
        "## 1. 当前存档身份",
        "",
        f"- 匹配状态：**{identity['status']}**（置信度 {identity['confidence']}）",
        f"- 自动写入：{'允许' if identity['can_auto_write'] else '禁止'}；只读研究：{'允许' if identity['can_read_only'] else '禁止'}",
        f"- 运行时证据：{result['environment']['runtime_evidence']}（{result['environment']['reason']}）",
        f"- 可加载候选数：{sum(1 for c in result['discovery']['candidates'] if not c['is_rolling_backup'])}",
        "",
        "匹配依据（逐条）：",
        "",
    ]
    for reason in identity["reasons"]:
        lines.append(f"- {reason}")
    lines.extend(
        [
            "",
            "候选明细：",
            "",
            "| 文件 | 大小 | 修改时间 | 是否锁定 | 内部元数据 | 存档名 | 构建 | 游戏日期 |",
            "|---|---:|---|---|---|---|---|---|",
        ]
    )
    for candidate in result["discovery"]["candidates"]:
        lines.append(
            "| {file_name} | {size:,} | {modified_at} | {locked} | {meta} | {save_name} | {build} | {game_date} |".format(
                file_name=_redacted(candidate["file_name"]),
                size=candidate["size_bytes"],
                modified_at=candidate["modified_at"],
                locked=candidate["is_locked"],
                meta=candidate["metadata_status"],
                save_name=_redacted(candidate["save_name"]) if candidate["save_name"] else "—",
                build=candidate["build"] or "—",
                game_date=candidate["game_date"] or "—",
            )
        )

    lines.extend(
        [
            "",
            "候选匹配置信度（无运行时证据时分数为 none，仅解释为什么不选）：",
            "",
            "| 文件 | 分数 | 独立匹配字段 | 冲突字段 | 置信度 | 是否排除 | 排除原因 |",
            "|---|---:|---:|---:|---|---|---|",
        ]
    )
    for item in identity.get("candidates", []):
        lines.append(
            "| {file} | {score} | {matches} | {conflicts} | {confidence} | {excluded} | {reason} |".format(
                file=_redacted(Path(item["path"]).name),
                score=item["score"],
                matches=item["independent_matches"],
                conflicts=item["conflicts"],
                confidence=item["confidence"],
                excluded="是" if item["excluded"] else "否",
                reason=item.get("exclusion_reason") or "—",
            )
        )

    lines.extend(
        [
            "",
            "## 2. 合同链规模",
            "",
            f"- 球员表：{fmsave_info['player_rows']:,}",
            f"- 合同表：{fmsave_info['contract_rows']:,}",
            f"- 有合同链的球员：{chain['players_with_chain']:,}",
            f"- 合同链记录：{chain['chain_records_total']:,}",
            f"- 多合同球员：{chain['multi_record_players']:,}；多俱乐部球员：{chain['multi_club_players']:,}；租借球员：{chain['loan_players']:,}；未来记录球员：{chain['future_record_players']:,}",
            "",
            "## 3. 字段级验证（真实样本）",
            "",
            f"- 样本覆盖：{coverage}",
            f"- 字段状态合计：{fields['status_totals']}",
            f"- 有异常的样本：{fields['samples_with_anomalies']}",
            f"- 已验证字段比例：{fields['verified_field_ratio']}",
            "",
            "> 本环境无法访问 FM27 游戏内合同页面，因此没有字段可以升级为 VERIFIED；",
            "> 这不是解析失败，而是**缺少独立对照证据**。",
            "",
            "## 4. 同日多俱乐部交叠专项审计",
            "",
            f"- 审计球员数：{burst['players_audited']}",
            f"- 分类计数：{burst['by_category']}",
            "",
            "> 同日多俱乐部交叠不等于数据错误；未据此生成任何转会事件。",
            "",
            "## 5. 历史转会还原",
            "",
            f"- 合同链派生事件：{result['reconstruction']['contract_events_generated']:,}（其中转会类事件 {result['reconstruction']['contract_events_transfer_like']}）",
        f"- 合同事件分类：{result['reconstruction']['contract_event_types']}",
        f"- 合同事件验证状态：{result['reconstruction']['contract_event_statuses']}",
        f"- 独立证据还原事件：{reconstruction['events_total']}",
            f"- 永久转会：{reconstruction['permanent_transfers']}（已验证 {reconstruction['verified_permanent_transfers']}）",
            f"- 未匹配到独立证据的俱乐部变化：{reconstruction['unmatched_club_changes']}",
            f"- 已知金额的事件：{reconstruction['events_with_known_fee']}",
            "",
            "> 没有独立交易证据时，历史转会数量必须为 0；合同链记录数不能当作转会笔数。",
            "",
            "## 6. 结论与限制",
            "",
        ]
    )
    if identity["status"] != "VERIFIED":
        lines.append(
            "- 当前存档身份为 **%s**：允许只读研究，但禁止自动写入活动事实库，也禁止自动切换当前存档。"
            % identity["status"]
        )
    lines.extend(
        [
            "- 真实数据：本报告中的球员/合同/合同链均来自本机真实 FM27 存档快照。",
            "- 合成数据：无。",
            "- 未能完成：游戏内合同页面逐字段对照、真实转会证据采集（需要读取器/UI 自动化）。",
            "- 因此本报告的整体状态为 **PARTIALLY_VERIFIED / 身份 AMBIGUOUS**，不能标记为 READY。",
            "",
        ]
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="V4.5.1 real save audit")
    parser.add_argument("--save", help="显式指定存档路径（默认使用最可能候选）")
    parser.add_argument("--sample-size", type=int, default=100)
    parser.add_argument("--json", type=Path, default=DEFAULT_DEST / "audit.json")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()

    result = run(args)
    _write_json(args.json, result)
    write_report(result, args.report)
    _log(f"JSON 证据：{args.json}")
    _log(f"Markdown 报告：{args.report}")
    _log(
        "结论：身份 {}；合同链派生事件 {}；独立证据转会 {}；字段验证样本 {}".format(
            result["identity_binding"]["status"],
            result["reconstruction"]["contract_events_generated"],
            result["reconstruction"]["counts"]["permanent_transfers"],
            result["sample"]["selection"]["coverage"]["union"],
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
