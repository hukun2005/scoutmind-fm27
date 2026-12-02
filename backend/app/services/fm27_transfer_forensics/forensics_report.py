"""取证报告生成：把真实存档分析结果汇总为可复核 JSON/Markdown。"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .constants import TRANSFER_SECTION, kind_label, status_semantics
from .field_semantics_validator import validate_status_semantics
from .object_reference_graph import build_reference_graph
from .runtime_memory_inspector import inspect_runtime_memory
from .save_section_scanner import read_section, scan_sections, section_schema
from .schema_registry import known_profiles, resolve_profile
from .save_structure_analyzer import analyze_walk
from .transfer_record_discovery import walk_transfer_rows


class _SaveContext:
    """一次性加载身份解析所需的球员/俱乐部索引（只读）。"""

    def __init__(self, save_path: str | Path) -> None:
        import fmsave

        self.save = fmsave.open(str(save_path), strict=False)
        self.info = self.save.info
        self.players_by_uid = {int(p.uid): p for p in self.save.players()}
        context = self.save._context
        self.records = context._cache.get("player_records")
        if self.records is None:
            # 触发一次玩家表构建，确保记录索引可用。
            self.save.players()
            self.records = context._cache.get("player_records")
        club_index = context._cache.get("club_index")
        if club_index is None:
            club_index = context.club_index
        self.club_index = club_index

    def player_uid_for_selector(self, selector: int) -> str | None:
        if not self.records:
            return None
        position = self.records.position_by_pindex.get(selector - 1)
        if position is None:
            return None
        return str(int(self.records.uids[position]))

    def player_current_club(self, selector: int) -> str | None:
        uid = self.player_uid_for_selector(selector)
        if uid is None:
            return None
        player = self.players_by_uid.get(int(uid))
        if player is None or player.club_uid is None:
            return None
        return str(int(player.club_uid))

    def club_uid_for_team(self, team_id: int | None) -> str | None:
        if team_id is None or team_id in (0, 0xFFFFFFFF):
            return None
        owner = self.club_index.affiliate_team_to_club.get(team_id) or (
            self.club_index.team_to_club.get(team_id)
        )
        if owner is None:
            return None
        return str(int(owner[0]))

    def club_name(self, uid: str | None) -> str | None:
        if uid is None:
            return None
        club = self.club_index.club_by_uid.get(int(uid))
        return getattr(club, "name", None) if club is not None else None


def run_forensics(save_path: str | Path) -> dict[str, object]:
    """对真实存档执行完整取证（只读）。"""

    path = Path(save_path)
    entries = scan_sections(path, names=[TRANSFER_SECTION])
    data = read_section(path, TRANSFER_SECTION)
    walk = walk_transfer_rows(data)
    structure = analyze_walk(walk)
    context = _SaveContext(path)
    build = getattr(context.info, "build", None)
    game_date = getattr(context.info, "game_date", None)

    gate: dict[str, object]
    try:
        profile = resolve_profile(build, section_schema(data))
        gate = {
            "state": "OPEN",
            "verification": profile.verification,
            "evidence": profile.evidence,
            "verified_rows": profile.verified_rows,
        }
    except Exception as exc:  # noqa: BLE001
        gate = {"state": "CLOSED", "reason": str(exc)}

    semantics = validate_status_semantics(
        walk.rows,
        player_club_uid=context.player_current_club,
        club_uid_for_team=context.club_uid_for_team,
        game_date=game_date,
    )
    graph = build_reference_graph(
        walk.rows,
        player_uid_for_selector=context.player_uid_for_selector,
        club_uid_for_team=context.club_uid_for_team,
    )
    memory = inspect_runtime_memory(build)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "save_path": str(path),
        "build": build,
        "game_date": str(game_date) if game_date else None,
        "section": TRANSFER_SECTION,
        "scanner": [entry.to_dict() for entry in entries],
        "gate": gate,
        "structure": structure.to_dict(),
        "semantics": semantics.to_dict(),
        "reference_graph": graph.to_dict(),
        "runtime_memory": memory,
        "schema_registry": known_profiles(),
        "honesty": {
            "read_only": True,
            "save_write": False,
            "memory_read": False,
            "ui_automation": False,
            "note": (
                "状态码语义以真实存档统计为证据；VERIFIED 之外一律保留原始码，"
                "不进入事实统计。"
            ),
        },
    }


def to_markdown(report: dict[str, object]) -> str:
    """生成便于人工复核的 Markdown 摘要。"""

    structure = report.get("structure", {})
    semantics = report.get("semantics", {}).get("conclusions", {})
    lines = [
        "# FM27 transfer_man 取证摘要",
        "",
        f"- 存档：`{report.get('save_path')}`",
        f"- build：`{report.get('build')}`",
        f"- 游戏日期：{report.get('game_date')}",
        f"- 分区字节：{structure.get('section_bytes')}",
        f"- schema：{structure.get('schema')}",
        f"- 声明行数：{structure.get('declared_rows')}",
        f"- 实际解析行数：{structure.get('parsed_rows')}",
        f"- 空槽位：{structure.get('empty_slots')}",
        f"- 版本闸门：{report.get('gate')}",
        "",
        "## 行类型分布",
        "",
    ]
    for kind, count in (structure.get("kind_counts") or {}).items():
        lines.append(f"- {kind}: {count}")
    lines += ["", "## 状态码结论", ""]
    for key, conclusion in semantics.items():
        lines.append(
            f"- `{key}` → {conclusion.get('status')} / {conclusion.get('verification')} "
            f"（样本 {conclusion.get('observed_total')}，"
            f"球员仍在买方比例 {conclusion.get('observed_club_match_rate')}）"
        )
    memory = report.get("runtime_memory", {})
    lines += [
        "",
        "## 运行时内存",
        "",
        f"- 能力：{memory.get('capability')}",
        f"- 原因：{memory.get('reason')}",
    ]
    return "\n".join(lines) + "\n"


def status_label(code: int) -> str:
    return status_semantics(code).status


def kind_name(kind: int) -> str:
    return kind_label(kind)
