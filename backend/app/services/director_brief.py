"""V4.3.2 Phase 1.5：AI 足球总监九段式结论。

普通用户先看结论，再看证据。九段固定为：

1. 当前球队情况；2. 最重要的三个问题；3. 最优先的三个行动；4. 转会需求；
5. 合同和财务风险；6. 值得培养的球员；7. 值得关注的市场机会；
8. 暂时不建议采取的行动；9. 数据可信度和缺失信息。

所有条目都带 ``evidence``（来源）与 ``confidence``；缺失数据写 ``gaps`` 或 ``unknown``，
绝不用 0 或电脑时间冒充真实数据。本模块只读。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..analytics.development import development_board
from ..analytics.squad import squad_overview
from ..analytics.trust import data_trust_summary
from ..utils import iso, utcnow
from . import club_context, squad_diagnostics

BRIEF_VERSION = "director-brief-1"
_CONFIDENCE_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}


def _min_confidence(*levels: str | None) -> str:
    known = [level for level in levels if level in _CONFIDENCE_RANK]
    return min(known, key=lambda level: _CONFIDENCE_RANK[level]) if known else "none"


def _item(label: str, detail: str, *, evidence: list[str] | None = None, confidence: str = "medium") -> dict[str, Any]:
    return {"label": label, "detail": detail, "evidence": evidence or [], "confidence": confidence}


def _section(
    key: str,
    title: str,
    items: list[dict[str, Any]],
    *,
    confidence: str = "medium",
    gaps: list[str] | None = None,
) -> dict[str, Any]:
    return {"key": key, "title": title, "items": items, "confidence": confidence, "gaps": gaps or []}


def _situation(ctx: dict[str, Any], overview: dict[str, Any], diagnosis: dict[str, Any] | None) -> dict[str, Any]:
    club = ctx.get("club") or {}
    manager = ctx.get("manager") or {}
    items = [
        _item("当前俱乐部", club.get("name") or "未确认", evidence=["club_context"], confidence="high" if club else "none"),
        _item(
            "联赛 / 赛季 / 游戏日期",
            " / ".join(
                part or "未知"
                for part in (ctx.get("league"), ctx.get("season"), ctx.get("game_date"))
            ),
            evidence=["club_context", f"game_date_source:{ctx.get('game_date_source')}"],
            confidence="high" if ctx.get("game_date") else "none",
        ),
        _item(
            "经理身份",
            f"{manager.get('name') or '未知'}（{manager.get('identity_state') or 'unknown'}）",
            evidence=["manager_career"],
            confidence="high" if manager.get("verified") else "low",
        ),
    ]
    if club:
        items.append(
            _item(
                "阵容规模与评分",
                f"{overview.get('squad_size') or 0} 人；综合评分 {overview.get('score') if overview.get('score') is not None else '数据不足'}",
                evidence=["squad_overview", f"algorithm:{overview.get('algorithm_version')}"],
                confidence="high" if overview.get("score") is not None else "low",
            )
        )
    if diagnosis:
        items.append(
            _item(
                "最近一次阵容诊断",
                f"{diagnosis.get('captured_at') or '未知'}；{'数据已变化，建议重新诊断' if diagnosis.get('stale') else '与当前数据一致'}",
                evidence=["squad_diagnostics", f"fingerprint:{str(diagnosis.get('fingerprint') or '')[:12]}"],
                confidence="medium",
            )
        )
    gaps = list(overview.get("data_gaps") or [])
    if not club:
        gaps.append("尚未确认执教俱乐部")
    return _section("situation", "当前球队情况", items, confidence="high" if club else "none", gaps=gaps)


def _problems(overview: dict[str, Any], diagnosis: dict[str, Any] | None) -> dict[str, Any]:
    weakness = list(overview.get("weakness") or [])
    actionable = [row for row in weakness if row.get("status") in {"空缺", "危险", "一般"}]
    items: list[dict[str, Any]] = []
    for row in actionable[:3]:
        items.append(
            _item(
                f"{row.get('slot_name')}：{row.get('status')}",
                str(row.get("suggestion") or ""),
                evidence=list(row.get("evidence") or []),
                confidence="high" if row.get("count") is not None else "low",
            )
        )
    gaps: list[str] = []
    if not actionable:
        gaps.append("当前阵容深度没有识别出明确短板；若数据不完整，该结论不成立")
    return _section(
        "problems",
        "最重要的三个问题",
        items,
        confidence="medium" if actionable else "low",
        gaps=gaps,
    )


def _actions(
    overview: dict[str, Any],
    contracts: dict[str, Any],
    problems_section: dict[str, Any],
) -> dict[str, Any]:
    actions: list[dict[str, Any]] = []
    weakness = [row for row in (overview.get("weakness") or []) if row.get("status") in {"空缺", "危险", "一般"}]
    for row in weakness[:2]:
        actions.append(
            _item(
                f"补强 {row.get('slot_name')}",
                str(row.get("suggestion") or ""),
                evidence=list(row.get("evidence") or []),
                confidence="medium",
            )
        )
    at_risk = int(contracts.get("at_risk_count") or 0)
    if at_risk:
        names = "、".join(str(name) for name in (contracts.get("at_risk_names") or [])[:5])
        actions.append(
            _item(
                "处理即将到期合同",
                f"{at_risk} 名球员 6 个月内到期：{names or '姓名缺失'}；先续约或定价出售",
                evidence=["contract_monitoring"],
                confidence="high",
            )
        )
    if not actions:
        actions.append(
            _item(
                "维持现状并补齐数据",
                "没有足够证据支持立即行动；先完成一次完整诊断与数据同步",
                evidence=["director_brief"],
                confidence="low",
            )
        )
    gaps = list(problems_section.get("gaps") or [])
    return _section("actions", "最优先的三个行动", actions[:3], confidence="medium", gaps=gaps)


def _recruitment(session: Session, save_id: int) -> dict[str, Any]:
    from . import recruitment_needs

    data = recruitment_needs.build(session, save_id)
    items = [
        _item(
            f"{need.get('position_name') or '未知位置'}：{need.get('need_label')}",
            f"{need.get('reason')}（优先级 {need.get('priority')}）",
            evidence=list(need.get("source") or []),
            confidence=str(need.get("confidence") or "low"),
        )
        for need in (data.get("items") or [])[:5]
    ]
    gaps = list(data.get("gaps") or [])
    if not data.get("available"):
        gaps.append(str(data.get("reason") or "无法生成引援需求"))
    if not items and data.get("available"):
        gaps.append("没有识别出引援需求")
    gaps.append("预算与工资空间未提供时，不给出具体报价")
    return _section("recruitment", "转会需求", items, confidence="medium" if items else "low", gaps=gaps)


def _contract_finance(overview: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    contracts = dict(overview.get("contracts") or {})
    wage = dict(overview.get("wage_structure") or {})
    items = [
        _item(
            "合同到期风险",
            f"{contracts.get('at_risk_count') or 0} 人 6 个月内到期",
            evidence=["contract_monitoring", f"today:{contracts.get('today')}"],
            confidence="high",
        ),
        _item(
            "工资结构",
            f"总工资 {wage.get('total') if wage.get('total') is not None else '未知'}；中位数 {wage.get('median') if wage.get('median') is not None else '未知'}",
            evidence=["wage_structure"],
            confidence="medium" if wage.get("total") is not None else "low",
        ),
        _item(
            "转会预算",
            "当前存档未提供预算字段，预算相关结论标记为未知，不按 0 处理",
            evidence=["field_coverage"],
            confidence="none",
        ),
    ]
    gaps = list(contracts.get("missing") or []) + list(wage.get("missing") or []) + list(ctx.get("warnings") or [])
    return _section("contract_finance", "合同和财务风险", items, confidence="medium", gaps=gaps)


def _development(session: Session, save_id: int) -> dict[str, Any]:
    board = development_board(session, save_id, limit=5, min_age=None)
    items = []
    for row in (board.get("items") or [])[:3]:
        player = row.get("player") or {}
        items.append(
            _item(
                str(player.get("name") or "未知球员"),
                f"{row.get('classification') or '趋势未知'}；每月 CA 变化 {row.get('overall_per_month')}",
                evidence=["development_board", f"algorithm:{board.get('algorithm_version')}"],
                confidence="medium",
            )
        )
    gaps = [] if items else [str(board.get("note") or "至少需要两个独立观测日期才能判断成长")]
    return _section("development", "值得培养的球员", items, confidence="medium" if items else "low", gaps=gaps)


def _market(session: Session, save_id: int) -> dict[str, Any]:
    from . import transfer_radar

    radar = transfer_radar.summary(session, save_id, auto_scan=False)
    items = []
    for row in (radar.get("top_recommendations") or [])[:3]:
        items.append(
            _item(
                str(row.get("name") or "未知球员"),
                f"{row.get('opportunity_type') or '机会'}；评分 {row.get('overall_score')}",
                evidence=["transfer_radar"],
                confidence="low",
            )
        )
    gaps = []
    if not items:
        gaps.append("尚未运行转会雷达扫描，或当前没有可用的市场机会")
    caps = radar.get("capabilities") or {}
    for key in ("transfer_intent_note",):
        if caps.get(key):
            gaps.append(str(caps[key]))
    return _section("market", "值得关注的市场机会", items, confidence="low" if items else "none", gaps=gaps)


def _avoid(ctx: dict[str, Any], diagnosis: dict[str, Any] | None, trust: dict[str, Any]) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    if not ctx.get("club"):
        items.append(_item("不要基于未确认的俱乐部做引援承诺", "当前没有可信的执教俱乐部", confidence="high"))
    if diagnosis and diagnosis.get("stale"):
        items.append(_item("不要按旧诊断直接决策", "阵容数据已变化，先重新诊断", confidence="high"))
    metrics = {str(metric.get("key")): metric for metric in (trust.get("metrics") or [])}
    if (metrics.get("market_value") or {}).get("state") in {"missing", "unavailable"}:
        items.append(_item("不要把市场参考价当作 FM27 当前身价", "身价字段覆盖率不足", confidence="high"))
    if (metrics.get("ca_pa") or {}).get("state") in {"missing", "insufficient", "unavailable"}:
        items.append(_item("不要仅凭 CA/PA 排名做引援决定", "CA/PA 覆盖不足", confidence="medium"))
    items.append(_item("不要自动报价、签约或出售", "AI 只提供方案，最终操作由用户在游戏内确认", confidence="high"))
    return _section("avoid", "暂时不建议采取的行动", items, confidence="high")


def _trust(trust: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    items = []
    for metric in (trust.get("metrics") or []):
        items.append(
            _item(
                str(metric.get("label") or metric.get("key")),
                f"{metric.get('state')}；覆盖 {metric.get('available')}/{metric.get('total')}",
                evidence=[str(metric.get("source") or "unknown")],
                confidence="high" if metric.get("state") == "verified" else "low",
            )
        )
    gaps = list(trust.get("notes") or []) + list(ctx.get("warnings") or [])
    return _section("data_trust", "数据可信度和缺失信息", items, confidence="medium", gaps=gaps)


def build(session: Session, save_id: int) -> dict[str, Any]:
    """生成九段式总监简报；只读，不写任何业务表。"""
    ctx = club_context.build(session, save_id, include_versions=False)
    overview = squad_overview(session, save_id)
    diagnosis = squad_diagnostics.latest_diagnostic(session, save_id)
    trust = data_trust_summary(session, save_id)
    problems = _problems(overview, diagnosis)
    sections = [
        _situation(ctx, overview, diagnosis),
        problems,
        _actions(overview, dict(overview.get("contracts") or {}), problems),
        _recruitment(session, save_id),
        _contract_finance(overview, ctx),
        _development(session, save_id),
        _market(session, save_id),
        _avoid(ctx, diagnosis, trust),
        _trust(trust, ctx),
    ]
    levels = [
        sections[0]["confidence"],  # situation
        sections[1]["confidence"],  # problems
        sections[2]["confidence"],  # actions
        sections[4]["confidence"],  # contract_finance
        sections[8]["confidence"],  # data_trust
    ]
    confidence = _min_confidence(*levels)
    if not ctx.get("club"):
        confidence = "none"
    warnings = list(dict.fromkeys(list(ctx.get("warnings") or []) + list(trust.get("notes") or [])))
    return {
        "save_id": save_id,
        "generated_at": iso(utcnow()),
        "algorithm_version": BRIEF_VERSION,
        "context_version": ctx.get("context_version"),
        "data_version": ctx.get("data_version"),
        "context": {
            "club": ctx.get("club"),
            "manager": ctx.get("manager"),
            "season": ctx.get("season"),
            "game_date": ctx.get("game_date"),
            "diagnostics": ctx.get("diagnostics"),
        },
        "sections": sections,
        "confidence": confidence,
        "warnings": warnings,
        "note": "结论基于当前存档可读数据；未知字段保持未知，建议在游戏内自行确认后执行。",
    }
