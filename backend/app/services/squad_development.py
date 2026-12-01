"""V4.3.2 Phase 4：阵容角色、发展计划、合同风险与阵容风险中心。

角色判断不只依赖 CA：同时使用位置内排名、出场时间、年龄、合同与潜力差。
成长趋势只在存在多个独立观测点（development_board）时展示；否则明确「待观察」。
所有风险条目都带原因与证据；未知数据不当作健康或 0。只读。
"""

from __future__ import annotations

from statistics import median
from typing import Any

from sqlalchemy.orm import Session

from ..analytics.development import development_board
from ..analytics.squad import roster, squad_overview
from ..utils import iso, utcnow
from . import game_clock

ALGORITHM_VERSION = "squad-development-1"

ROLE_LABELS = {
    "core": "主力核心",
    "important_rotation": "重要轮换",
    "rotation": "普通轮换",
    "prospect": "年轻培养",
    "fringe": "边缘球员",
    "sellable": "可出售",
}

ROLE_ORDER = {key: index for index, key in enumerate(ROLE_LABELS)}


def _months_between(start: Any, end: Any) -> int | None:
    if start is None or end is None:
        return None
    return (end.year - start.year) * 12 + (end.month - start.month)


def _safe_median(values: list[int]) -> int | None:
    return int(median(values)) if values else None


def _player_row(player: Any, *, squad_max_minutes: int | None, slot_rank: int, median_ca: int | None) -> dict[str, Any]:
    share = (
        float(player.minutes_played) / float(squad_max_minutes)
        if player.minutes_played is not None and squad_max_minutes
        else None
    )
    gap = (
        int(player.pa) - int(player.ca)
        if player.pa is not None and player.ca is not None
        else None
    )
    return {
        "instance_id": player.instance_id,
        "name": player.name,
        "slot": player.slot,
        "position": player.position,
        "age": player.age,
        "ca": player.ca,
        "pa": player.pa,
        "wage": player.wage,
        "market_value": player.market_value,
        "contract_end": player.contract_end.isoformat() if player.contract_end else None,
        "minutes_played": player.minutes_played,
        "appearances": player.appearances,
        "minutes_share": round(share, 3) if share is not None else None,
        "potential_gap": gap,
        "slot_rank": slot_rank,
        "ca_vs_median": (
            "above" if player.ca is not None and median_ca is not None and player.ca >= median_ca
            else "below" if player.ca is not None and median_ca is not None
            else "unknown"
        ),
    }


def _classify(row: dict[str, Any]) -> tuple[str, list[str]]:
    age = row["age"]
    share = row["minutes_share"]
    gap = row["potential_gap"]
    rank = row["slot_rank"]
    above = row["ca_vs_median"] == "above"
    evidence: list[str] = []
    if age is not None and age <= 21 and gap is not None and gap >= 10:
        evidence.append(f"{age} 岁，潜力差 {gap}")
        if share is not None and share < 0.25:
            evidence.append(f"出场时间占比 {share:.0%}，需要发展空间")
        return "prospect", evidence
    if rank == 0 and above:
        evidence.append("同位置 CA 第一且不低于队内中位数")
        return "core", evidence
    if rank <= 1 and share is not None and share >= 0.4:
        evidence.append(f"同位置第 {rank + 1}，出场占比 {share:.0%}")
        return "important_rotation", evidence
    if share is not None and share >= 0.2:
        evidence.append(f"出场占比 {share:.0%}")
        return "rotation", evidence
    if age is not None and age >= 30 and not above:
        evidence.append(f"{age} 岁且能力低于队内中位数")
        return "sellable", evidence
    evidence.append("出场时间有限且未满足培养条件")
    return "fringe", evidence


def roles(session: Session, save_id: int) -> dict[str, Any]:
    """把阵容分成六类角色；没有俱乐部时 available=False。"""
    overview = squad_overview(session, save_id)
    club = overview.get("club")
    if not club:
        return {
            "save_id": save_id,
            "available": False,
            "reason": "尚未确认执教俱乐部，无法分析球员角色",
            "items": [],
            "summary": {},
            "algorithm_version": ALGORITHM_VERSION,
        }
    players = roster(session, save_id, club["id"])
    cas = [player.ca for player in players if player.ca is not None]
    median_ca = _safe_median(cas)
    minutes = [player.minutes_played for player in players if player.minutes_played is not None]
    squad_max_minutes = max(minutes) if minutes else None
    by_slot: dict[str, list[Any]] = {}
    for player in players:
        by_slot.setdefault(player.slot or "UNKNOWN", []).append(player)
    ranks: dict[int, int] = {}
    for members in by_slot.values():
        ordered = sorted(members, key=lambda item: (item.ca is None, -(item.ca or 0)))
        for index, player in enumerate(ordered):
            ranks[player.instance_id] = index
    items = []
    summary: dict[str, int] = {}
    for player in players:
        row = _player_row(
            player,
            squad_max_minutes=squad_max_minutes,
            slot_rank=ranks.get(player.instance_id, 0),
            median_ca=median_ca,
        )
        role, evidence = _classify(row)
        row["role"] = role
        row["role_label"] = ROLE_LABELS[role]
        row["evidence"] = evidence
        row["confidence"] = "medium" if player.minutes_played is not None else "low"
        items.append(row)
        summary[role] = summary.get(role, 0) + 1
    items.sort(key=lambda item: (ROLE_ORDER[item["role"]], -(item["ca"] or 0)))
    return {
        "save_id": save_id,
        "available": True,
        "club": club,
        "items": items,
        "summary": summary,
        "role_labels": ROLE_LABELS,
        "gaps": (["缺少出场时间，角色判断可信度降低"] if not minutes else []) + list(overview.get("data_gaps") or []),
        "algorithm_version": ALGORITHM_VERSION,
        "generated_at": iso(utcnow()),
    }


def development_plan(session: Session, save_id: int) -> dict[str, Any]:
    """培养优先级与租借建议；没有两个观测点时只给「待观察」，不给成长趋势。"""
    overview = squad_overview(session, save_id)
    club = overview.get("club")
    if not club:
        return {
            "save_id": save_id,
            "available": False,
            "reason": "尚未确认执教俱乐部，无法制定发展计划",
            "items": [],
            "gaps": [],
            "algorithm_version": ALGORITHM_VERSION,
        }
    players = roster(session, save_id, club["id"])
    role_data = {item["instance_id"]: item for item in roles(session, save_id)["items"]}
    board = development_board(session, save_id, limit=50, min_age=None)
    trend = {item["player"]["instance_id"]: item for item in (board.get("items") or [])}
    minutes = [player.minutes_played for player in players if player.minutes_played is not None]
    squad_max_minutes = max(minutes) if minutes else None
    items = []
    for player in players:
        role = role_data.get(player.instance_id) or {}
        if role.get("role") not in {"prospect", "fringe", "rotation"}:
            continue
        share = (
            float(player.minutes_played) / float(squad_max_minutes)
            if player.minutes_played is not None and squad_max_minutes
            else None
        )
        gap = (
            int(player.pa) - int(player.ca)
            if player.pa is not None and player.ca is not None
            else None
        )
        trend_row = trend.get(player.instance_id)
        priority = "high" if role.get("role") == "prospect" and (gap or 0) >= 12 else "medium" if role.get("role") == "prospect" else "low"
        loan = bool(
            player.age is not None
            and player.age <= 22
            and share is not None
            and share < 0.3
        )
        reasons: list[str] = [f"角色：{role.get('role_label')}"]
        if gap is not None:
            reasons.append(f"潜力差 {gap}")
        if share is not None:
            reasons.append(f"出场占比 {share:.0%}")
        items.append(
            {
                "instance_id": player.instance_id,
                "name": player.name,
                "age": player.age,
                "ca": player.ca,
                "pa": player.pa,
                "role": role.get("role"),
                "priority": priority,
                "loan_recommended": loan,
                "trend_available": trend_row is not None,
                "classification": (trend_row or {}).get("classification"),
                "overall_per_month": (trend_row or {}).get("overall_per_month"),
                "reasons": reasons,
                "confidence": "medium" if player.minutes_played is not None and trend_row else "low",
            }
        )
    order = {"high": 0, "medium": 1, "low": 2}
    items.sort(key=lambda item: (order[item["priority"]], -(item["pa"] or 0)))
    gaps = []
    if not trend:
        gaps.append("没有球员满足至少两个独立观测点，成长趋势标记为待观察")
    gaps.extend(overview.get("data_gaps") or [])
    return {
        "save_id": save_id,
        "available": True,
        "club": club,
        "items": items,
        "gaps": gaps,
        "algorithm_version": ALGORITHM_VERSION,
        "generated_at": iso(utcnow()),
        "note": "只有趋势可用的球员才展示成长率；其余仅给培养优先级。",
    }


def contract_risk_center(session: Session, save_id: int) -> dict[str, Any]:
    """合同风险：到期、高薪低贡献、年龄与合同窗口不匹配。"""
    overview = squad_overview(session, save_id)
    club = overview.get("club")
    if not club:
        return {"save_id": save_id, "available": False, "reason": "尚未确认执教俱乐部", "items": [], "gaps": []}
    players = roster(session, save_id, club["id"])
    today = game_clock.trusted_date(session, save_id)
    if today is None:
        # 游戏日期不可信时不得用电脑日期推算合同剩余月数：暂停该分析并明确说明。
        return {
            "save_id": save_id,
            "available": False,
            "reason": "游戏日期暂不可用，部分时间相关分析已暂停。",
            "club": club,
            "reference_date": None,
            "items": [],
            "summary": {"total": 0, "critical": 0, "high": 0},
            "gaps": ["游戏日期未验证：合同到期风险分析已暂停"],
            "algorithm_version": ALGORITHM_VERSION,
            "generated_at": iso(utcnow()),
        }
    cas = [player.ca for player in players if player.ca is not None]
    median_ca = _safe_median(cas)
    wages = [player.wage for player in players if player.wage is not None]
    wage_p75 = sorted(wages)[int(len(wages) * 0.75)] if wages else None
    minutes = [player.minutes_played for player in players if player.minutes_played is not None]
    minutes_median = int(median(minutes)) if minutes else None
    items = []
    for player in players:
        if player.contract_end is None:
            continue
        months = _months_between(today, player.contract_end)
        if months is None:
            continue
        reasons: list[str] = []
        priority = "low"
        action = "观察"
        if months < 0:
            priority, action = "critical", "合同已过期，立即处理"
            reasons.append("合同已过期")
        elif months <= 6:
            priority, action = "critical", "立即续约或出售"
            reasons.append(f"{months} 个月内到期")
        elif months <= 12:
            priority, action = "high", "启动续约谈判或评估出售"
            reasons.append(f"{months} 个月内到期")
        if median_ca is not None and player.ca is not None and player.ca >= median_ca and months <= 12:
            reasons.append("能力不低于队内中位数，流失代价高")
            priority = "critical" if months <= 6 else "high"
        if (
            wage_p75 is not None
            and minutes_median is not None
            and player.wage is not None
            and player.minutes_played is not None
            and player.wage >= wage_p75
            and player.minutes_played < minutes_median
        ):
            reasons.append("工资处于队内前 25%，出场低于中位数")
            if priority == "low":
                priority = "medium"
                action = "评估降薪续约或出售"
        if player.age is not None and player.age >= 31 and months <= 24:
            reasons.append(f"{player.age} 岁，合同剩余 {months} 个月")
            if priority == "low":
                priority = "medium"
                action = "避免高薪长约"
        if not reasons:
            continue
        items.append(
            {
                "instance_id": player.instance_id,
                "name": player.name,
                "age": player.age,
                "ca": player.ca,
                "wage": player.wage,
                "market_value": player.market_value,
                "contract_end": player.contract_end.isoformat(),
                "months_remaining": months,
                "priority": priority,
                "recommended_action": action,
                "reasons": reasons,
                "confidence": "high" if player.contract_end is not None else "low",
            }
        )
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    items.sort(key=lambda item: (order[item["priority"]], item["months_remaining"]))
    gaps = list((overview.get("contracts") or {}).get("missing") or [])
    gaps.extend(overview.get("data_gaps") or [])
    return {
        "save_id": save_id,
        "available": True,
        "club": club,
        "reference_date": today.isoformat(),
        "items": items,
        "summary": {
            "total": len(items),
            "critical": sum(1 for item in items if item["priority"] == "critical"),
            "high": sum(1 for item in items if item["priority"] == "high"),
        },
        "gaps": gaps,
        "algorithm_version": ALGORITHM_VERSION,
        "generated_at": iso(utcnow()),
    }


def risk_center(session: Session, save_id: int) -> dict[str, Any]:
    """整合位置、年龄、合同、财务、可用性与关键球员依赖，每条风险都带原因。"""
    overview = squad_overview(session, save_id)
    club = overview.get("club")
    if not club:
        return {
            "save_id": save_id,
            "available": False,
            "reason": "尚未确认执教俱乐部，无法生成阵容风险",
            "categories": [],
            "score": None,
            "gaps": ["club_unresolved"],
        }
    risks: list[dict[str, Any]] = []
    for row in overview.get("depth") or []:
        if row.get("status") in {"空缺", "危险"}:
            risks.append(
                {
                    "category": "position_depth",
                    "severity": "critical" if row.get("status") == "空缺" else "high",
                    "title": f"{row.get('slot_name')} {row.get('status')}",
                    "reason": str(row.get("suggestion") or ""),
                    "evidence": [f"{row.get('count')} 人 / 最低 {row.get('required')} 人"],
                }
            )
    for item in contract_risk_center(session, save_id)["items"][:5]:
        risks.append(
            {
                "category": "contract",
                "severity": "high" if item["priority"] in {"critical", "high"} else "medium",
                "title": f"{item['name']} 合同风险",
                "reason": "；".join(item["reasons"]),
                "evidence": [f"合同 {item['contract_end']}"],
            }
        )
    age = overview.get("age_structure") or {}
    average_age = age.get("average_age")
    if isinstance(average_age, (int, float)) and average_age >= 30:
        risks.append(
            {
                "category": "age_structure",
                "severity": "medium",
                "title": "阵容平均年龄偏高",
                "reason": f"平均年龄 {round(float(average_age), 1)}，需要关注更新换代",
                "evidence": ["age_structure"],
            }
        )
    players = roster(session, save_id, club["id"])
    cas = [player.ca for player in players if player.ca is not None]
    if len(cas) >= 5:
        top3 = sorted(cas, reverse=True)[:3]
        dependency = sum(top3) / sum(cas)
        if dependency >= 0.35:
            risks.append(
                {
                    "category": "key_player_dependency",
                    "severity": "medium",
                    "title": "关键球员依赖",
                    "reason": f"CA 前 3 名占全队 {dependency:.0%}，受伤或离队影响大",
                    "evidence": ["squad_overview"],
                }
            )
    risks.append(
        {
            "category": "availability",
            "severity": "unknown",
            "title": "伤病与停赛未知",
            "reason": "当前数据源未提供伤病/停赛字段，无法确认可用性",
            "evidence": ["field_coverage"],
        }
    )
    risks.append(
        {
            "category": "financial",
            "severity": "unknown",
            "title": "转会预算未知",
            "reason": "当前存档没有预算字段，无法评估引援可行性",
            "evidence": ["field_coverage"],
        }
    )
    severity_score = {"critical": 4, "high": 3, "medium": 2, "low": 1}
    score = sum(severity_score.get(item["severity"], 0) for item in risks)
    by_category: dict[str, int] = {}
    for item in risks:
        by_category[item["category"]] = by_category.get(item["category"], 0) + 1
    return {
        "save_id": save_id,
        "available": True,
        "club": club,
        "categories": risks,
        "summary": {"total": len(risks), "by_category": by_category, "severity_score": score},
        "gaps": list(overview.get("data_gaps") or []),
        "algorithm_version": ALGORITHM_VERSION,
        "generated_at": iso(utcnow()),
        "note": "未知项（伤病/预算）单独标记为 unknown，不当作无风险。",
    }
