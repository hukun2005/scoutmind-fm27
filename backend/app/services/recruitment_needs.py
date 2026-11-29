"""V4.3.2 Phase 2.1：由当前阵容自动生成引援需求（Recruitment Needs）。

需求来源只使用真实可读数据：

* 位置深度短板（``squad_overview.weakness``）；
* 合同即将到期且仍重要的球员；
* 高工资但出场贡献偏低的球员；
* 人员过剩位置。

每条需求包含位置、优先级、原因、目标画像、预算状态、来源与可信度；
预算/工资上限未知时明确写 ``unknown``，不补 0。本模块只读。
"""

from __future__ import annotations

from statistics import median
from typing import Any

from sqlalchemy.orm import Session

from ..analytics.squad import roster, squad_overview
from ..utils import iso, utcnow

ALGORITHM_VERSION = "recruitment-needs-1"

_PRIORITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}
_STATUS_NEED = {
    "空缺": ("buy", "critical"),
    "危险": ("buy", "high"),
    "一般": ("depth", "medium"),
    "拥挤": ("sell_or_loan", "medium"),
}
_TYPE_LABEL = {
    "buy": "引援",
    "depth": "补强替补",
    "sell_or_loan": "出售或外租",
    "renew": "续约",
    "sell": "评估出售",
}


def _months_between(start: Any, end: Any) -> int | None:
    if start is None or end is None:
        return None
    return (end.year - start.year) * 12 + (end.month - start.month)


def _target_age_range(average_age: float | None) -> list[int] | None:
    if average_age is None:
        return None
    if average_age >= 29:
        return [18, 24]
    if average_age >= 27:
        return [20, 27]
    return [23, 29]


def _need(
    *,
    key: str,
    slot: str | None,
    slot_name: str | None,
    need_type: str,
    priority: str,
    reason: str,
    evidence: list[str],
    source: list[str],
    confidence: str,
    target: dict[str, Any] | None = None,
    related_players: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "key": key,
        "position_slot": slot,
        "position_name": slot_name,
        "need_type": need_type,
        "need_label": _TYPE_LABEL.get(need_type, need_type),
        "priority": priority,
        "reason": reason,
        "evidence": evidence,
        "source": source,
        "confidence": confidence,
        "target": target or {},
        "related_players": related_players or [],
        "budget": {
            "state": "unknown",
            "value": None,
            "note": "当前存档未提供转会预算/工资上限，不给出具体金额承诺",
        },
    }


def build(session: Session, save_id: int) -> dict[str, Any]:
    """生成需求列表；没有俱乐部或没有阵容数据时返回 available=False 与原因。"""
    overview = squad_overview(session, save_id)
    club = overview.get("club")
    if not club:
        return {
            "save_id": save_id,
            "available": False,
            "reason": "尚未确认执教俱乐部，无法生成引援需求",
            "club": None,
            "items": [],
            "summary": {"total": 0, "by_priority": {}, "by_type": {}},
            "algorithm_version": ALGORITHM_VERSION,
            "generated_at": iso(utcnow()),
        }
    players = roster(session, save_id, club["id"])
    ages = [player.age for player in players if player.age is not None]
    cas = [player.ca for player in players if player.ca is not None]
    wages = [player.wage for player in players if player.wage is not None]
    minutes = [player.minutes_played for player in players if player.minutes_played is not None]
    median_ca = median(cas) if cas else None
    average_age = sum(ages) / len(ages) if ages else None
    age_range = _target_age_range(average_age)
    wage_p75 = sorted(wages)[int(len(wages) * 0.75)] if wages else None
    minutes_median = median(minutes) if minutes else None
    reference_date = None
    contracts = dict(overview.get("contracts") or {})
    today_text = contracts.get("today")
    if today_text:
        from datetime import date

        reference_date = date.fromisoformat(str(today_text))

    items: list[dict[str, Any]] = []
    for row in overview.get("depth") or []:
        status = str(row.get("status") or "")
        mapping = _STATUS_NEED.get(status)
        if mapping is None:
            continue
        need_type, priority = mapping
        slot = str(row.get("slot") or "") or None
        name = str(row.get("slot_name") or slot or "未知位置")
        items.append(
            _need(
                key=f"{need_type}:{slot}",
                slot=slot,
                slot_name=name,
                need_type=need_type,
                priority=priority,
                reason=str(row.get("suggestion") or ""),
                evidence=[
                    f"该位置 {row.get('count')} 人，最低要求 {row.get('required')} 人",
                    f"覆盖率 {float(row.get('coverage') or 0) * 100:.0f}%，替补质量 {float(row.get('depth_quality') or 0) * 100:.0f}%",
                ],
                source=["squad_overview", "position_depth"],
                confidence="high" if row.get("count") is not None else "low",
                target={
                    "age_range": age_range,
                    "ability_hint": f"CA ≥ {round(median_ca)}" if median_ca is not None else None,
                    "profile": "即战力优先" if priority in {"critical", "high"} else "轮换与潜力",
                    "budget": {"state": "unknown", "value": None},
                },
            )
        )

    # 合同即将到期且仍高于队内中位能力的球员 → 续约需求。
    for player in players:
        if player.contract_end is None or reference_date is None:
            continue
        months = _months_between(reference_date, player.contract_end)
        if months is None or months > 12 or months < 0:
            continue
        if median_ca is not None and (player.ca is None or player.ca < median_ca):
            continue
        items.append(
            _need(
                key=f"renew:{player.instance_id}",
                slot=player.slot,
                slot_name=None,
                need_type="renew",
                priority="high",
                reason=f"{player.name} 合同 {months} 个月后到期，且能力不低于队内中位数",
                evidence=[f"contract_end={player.contract_end.isoformat()}", f"ca={player.ca}"],
                source=["contract_monitoring"],
                confidence="high",
                related_players=[{"instance_id": player.instance_id, "name": player.name}],
            )
        )

    # 高工资但出场时间低于中位数 → 评估出售。
    if wage_p75 is not None and minutes_median is not None:
        for player in players:
            if player.wage is None or player.minutes_played is None:
                continue
            if player.wage < wage_p75 or player.minutes_played >= minutes_median:
                continue
            items.append(
                _need(
                    key=f"sell:{player.instance_id}",
                    slot=player.slot,
                    slot_name=None,
                    need_type="sell",
                    priority="medium",
                    reason=f"{player.name} 工资处于队内前 25%，但出场时间低于中位数",
                    evidence=[
                        f"wage={player.wage}",
                        f"minutes_played={player.minutes_played}",
                        f"wage_p75={wage_p75}",
                        f"minutes_median={minutes_median}",
                    ],
                    source=["wage_structure", "player_statistics"],
                    confidence="medium",
                    related_players=[{"instance_id": player.instance_id, "name": player.name}],
                )
            )

    items.sort(key=lambda item: (_PRIORITY_ORDER.get(str(item["priority"]), 9), str(item["key"])))
    by_priority: dict[str, int] = {}
    by_type: dict[str, int] = {}
    for item in items:
        by_priority[item["priority"]] = by_priority.get(item["priority"], 0) + 1
        by_type[item["need_type"]] = by_type.get(item["need_type"], 0) + 1
    return {
        "save_id": save_id,
        "available": True,
        "club": club,
        "items": items,
        "summary": {"total": len(items), "by_priority": by_priority, "by_type": by_type},
        "context": {
            "squad_size": len(players),
            "average_age": round(average_age, 1) if average_age is not None else None,
            "median_ca": round(median_ca, 1) if median_ca is not None else None,
            "wage_p75": wage_p75,
            "minutes_median": minutes_median,
            "contracts_at_risk": contracts.get("at_risk_count"),
        },
        "gaps": list(overview.get("data_gaps") or []),
        "algorithm_version": ALGORITHM_VERSION,
        "generated_at": iso(utcnow()),
        "note": "需求来自真实阵容与合同数据；预算未知时不给具体金额。",
    }
