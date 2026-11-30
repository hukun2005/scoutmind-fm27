"""V4.3.2 Phase 2.3：七维引援适配评分与续约/出售方案。

七维：Ability Fit / Tactical Fit / Squad Need / Financial Fit / Development Value /
Availability / Data Confidence。六维基础评分保持原口径不变，本模块只做适配扩展：

* Squad Need 来自当前阵容深度短板；
* Financial Fit 只在用户提供预算/工资上限时计算，否则为 unknown；
* Availability 优先使用真实可用性记录；没有时用出场时间做代理并明确标注；
* Data Confidence 按关键字段覆盖率计算；缺数据不补满分。

只读，不写业务表。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..analytics.players import latest_snapshot
from ..analytics.recruitment import player_score
from ..analytics.squad import roster, squad_overview
from ..models import PlayerAvailability, PlayerInstance
from ..utils import iso, utcnow
from . import game_clock
from .transfer_director import valuation_summary

ALGORITHM_VERSION = "transfer-fit-1"

WEIGHTS = {
    "ability_fit": 0.22,
    "tactical_fit": 0.16,
    "squad_need": 0.18,
    "financial_fit": 0.12,
    "development_value": 0.14,
    "availability": 0.08,
    "data_confidence": 0.10,
}

LABELS = {
    "ability_fit": "能力适配",
    "tactical_fit": "战术适配",
    "squad_need": "阵容需求",
    "financial_fit": "财务适配",
    "development_value": "发展价值",
    "availability": "可用性",
    "data_confidence": "数据可信度",
}

_NEED_SCORE = {"空缺": 100.0, "危险": 85.0, "一般": 65.0, "良好": 35.0, "拥挤": 15.0}


def _dimension(
    key: str,
    value: float | None,
    *,
    source: str,
    evidence: str,
    missing: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "key": key,
        "label": LABELS[key],
        "value": None if value is None else round(max(0.0, min(100.0, float(value))), 2),
        "weight": WEIGHTS[key],
        "source": source,
        "evidence": evidence,
        "missing": missing or [],
    }


def _base_value(dimensions: list[dict[str, Any]], key: str) -> float | None:
    for item in dimensions:
        if item.get("key") == key:
            value = item.get("value")
            return float(value) if value is not None else None
    return None


def _squad_need(session: Session, save_id: int, slot: str | None) -> tuple[float | None, str, list[str]]:
    overview = squad_overview(session, save_id)
    if not overview.get("club"):
        return None, "未确认俱乐部，无法判断阵容需求", ["club"]
    for row in overview.get("depth") or []:
        if row.get("slot") == slot:
            status = str(row.get("status") or "")
            value = _NEED_SCORE.get(status)
            if value is None:
                continue
            evidence = (
                f"位置 {row.get('slot_name')} 状态为「{status}」：{row.get('suggestion')}；"
                f"当前 {row.get('count')} 人，最低要求 {row.get('required')} 人"
            )
            return value, evidence, []
    return None, "该位置不在当前深度评估范围内", ["position_depth"]


def _financial_fit(
    player: dict[str, Any], budget: float | None, wage_cap: float | None
) -> tuple[float | None, str, list[str]]:
    parts: list[float] = []
    evidence: list[str] = []
    missing: list[str] = []
    value = player.get("market_value")
    wage = player.get("wage")
    if budget is not None:
        if value is None:
            missing.append("market_value")
        else:
            ratio = float(value) / float(budget) if budget > 0 else 99.0
            parts.append(100.0 if ratio <= 0.5 else 85.0 if ratio <= 0.75 else 70.0 if ratio <= 1 else 40.0 if ratio <= 1.25 else 10.0)
            evidence.append(f"身价 {value} / 预算 {budget} = {round(ratio, 2)}")
    else:
        missing.append("transfer_budget")
    if wage_cap is not None:
        if wage is None:
            missing.append("wage")
        else:
            ratio = float(wage) / float(wage_cap) if wage_cap > 0 else 99.0
            parts.append(100.0 if ratio <= 0.5 else 80.0 if ratio <= 0.8 else 60.0 if ratio <= 1 else 20.0)
            evidence.append(f"工资 {wage} / 工资上限 {wage_cap} = {round(ratio, 2)}")
    else:
        missing.append("wage_cap")
    if not parts:
        return None, "预算与工资上限未提供，无法判断财务适配", sorted(set(missing))
    return sum(parts) / len(parts), "；".join(evidence), sorted(set(missing))


def _availability(session: Session, instance_id: int, player: dict[str, Any]) -> tuple[float | None, str, list[str], str]:
    row = session.scalar(
        select(PlayerAvailability)
        .where(PlayerAvailability.player_instance_id == instance_id)
        .order_by(PlayerAvailability.observed_at.desc())
        .limit(1)
    )
    if row is not None and row.injured is not None:
        value = 30.0 if row.injured else 100.0
        note = "真实可用性记录"
        if row.expected_return_date:
            note += f"；预计回归 {row.expected_return_date.isoformat()}"
        return value, note, [], "availability_record"
    minutes = player.get("minutes_played")
    appearances = player.get("appearances")
    if minutes is not None and appearances:
        value = min(100.0, float(minutes) / (float(appearances) * 90.0) * 100.0)
        return value, "出场时间代理（不是伤病状态）", ["injury_status"], "minutes_proxy"
    return None, "没有可用性记录，也没有足够的出场数据", ["injury_status", "minutes_played"], "unknown"


def _data_confidence(player: dict[str, Any]) -> tuple[float, list[str]]:
    fields = ("ca", "pa", "market_value", "wage", "contract_end", "minutes_played", "position")
    missing = [field for field in fields if player.get(field) is None]
    available = len(fields) - len(missing)
    return round(available / len(fields) * 100, 2), missing


def score(
    session: Session,
    save_id: int,
    instance_id: int,
    *,
    budget: float | None = None,
    wage_cap: float | None = None,
) -> dict[str, Any]:
    """七维适配评分；未知维度不参与加权，不按 0 或满分处理。"""
    base = player_score(session, save_id, instance_id)
    player = dict(base.get("player") or {})
    slot = player.get("slot")
    base_dimensions = list(base.get("dimensions") or [])

    ability = _base_value(base_dimensions, "ability")
    tactical = _base_value(base_dimensions, "fit")
    potential = _base_value(base_dimensions, "potential")
    room = _base_value(base_dimensions, "room")
    development = None
    if potential is not None and room is not None:
        development = (potential + room) / 2
    elif potential is not None:
        development = potential
    elif room is not None:
        development = room

    need_value, need_evidence, need_missing = _squad_need(session, save_id, slot)
    financial_value, financial_evidence, financial_missing = _financial_fit(player, budget, wage_cap)
    availability_value, availability_evidence, availability_missing, availability_source = _availability(
        session, instance_id, player
    )
    data_value, data_missing = _data_confidence(player)

    dimensions = [
        _dimension("ability_fit", ability, source="CA/attributes", evidence=f"基础六维能力分 {ability}"),
        _dimension("tactical_fit", tactical, source="position_template", evidence=f"基础六维战术适配分 {tactical}"),
        _dimension("squad_need", need_value, source="squad_depth", evidence=need_evidence, missing=need_missing),
        _dimension("financial_fit", financial_value, source="budget/wage_cap", evidence=financial_evidence, missing=financial_missing),
        _dimension("development_value", development, source="potential/room", evidence=f"潜力 {potential}；发展空间 {room}"),
        _dimension("availability", availability_value, source=availability_source, evidence=availability_evidence, missing=availability_missing),
        _dimension("data_confidence", data_value, source="field_coverage", evidence=f"缺失字段：{', '.join(data_missing) or '无'}", missing=data_missing),
    ]
    available = [item for item in dimensions if item["value"] is not None]
    weight_sum = sum(float(item["weight"]) for item in available)
    total = (
        round(sum(float(item["value"]) * float(item["weight"]) for item in available) / weight_sum, 2)
        if weight_sum > 0
        else None
    )
    grade = (
        "S" if total is not None and total >= 85
        else "A" if total is not None and total >= 75
        else "B" if total is not None and total >= 65
        else "C" if total is not None and total >= 55
        else "D"
    )
    return {
        "save_id": save_id,
        "instance_id": instance_id,
        "player": player,
        "score": total,
        "grade": grade,
        "coverage": round(weight_sum, 2),
        "dimensions": dimensions,
        "weights": WEIGHTS,
        "base_six_dimension": {
            "score": base.get("score"),
            "grade": base.get("grade"),
            "dimensions": base_dimensions,
        },
        "strengths": base.get("strengths") or [],
        "risks": base.get("risks") or [],
        "notes": [
            "总分只使用当前可得的维度；未知维度不参与加权。",
            "财务适配仅在提供预算/工资上限时计算；可用性优先使用真实记录。",
        ],
        "algorithm_version": ALGORITHM_VERSION,
        "generated_at": iso(utcnow()),
    }


def _months_between(start: date | None, end: date | None) -> int | None:
    if start is None or end is None:
        return None
    return (end.year - start.year) * 12 + (end.month - start.month)


def renewal_plan(session: Session, save_id: int, instance_id: int) -> dict[str, Any]:
    """续约 vs 出售的方向建议；金额未知时不给确定成本差。"""
    instance = session.get(PlayerInstance, instance_id)
    if instance is None or instance.fm_save_id != save_id:
        raise ValueError("player instance not found in this save")
    snapshot = latest_snapshot(session, instance_id)
    if snapshot is None:
        raise ValueError("player has no snapshot")
    overview = squad_overview(session, save_id)
    players = roster(session, save_id, (overview.get("club") or {}).get("id"))
    cas = [player.ca for player in players if player.ca is not None]
    median_ca = sorted(cas)[len(cas) // 2] if cas else None
    today = game_clock.reference_date(session, save_id)
    months = _months_between(today, snapshot.contract_end)
    valuation = valuation_summary(session, instance_id)
    age = snapshot.age
    ca = snapshot.ca
    market_value = snapshot.market_value
    wage = snapshot.wage

    reasons: list[str] = []
    if snapshot.contract_end is None:
        recommendation = "insufficient_data"
        reasons.append("合同到期日未知，无法判断续约窗口")
    elif months is not None and months < 0:
        recommendation = "expired"
        reasons.append("合同已过期，续约与出售选项都已失效")
    elif months is not None and months <= 12 and age is not None and age >= 31:
        recommendation = "sell_now"
        reasons.append("合同 12 个月内到期且年龄 31+，继续拖延可能导致自由身流失")
    elif age is not None and age <= 27 and median_ca is not None and ca is not None and ca >= median_ca:
        recommendation = "extend"
        reasons.append("年龄 27 岁及以下且能力不低于队内中位数，优先续约锁定资产")
    elif market_value is None:
        recommendation = "insufficient_data"
        reasons.append("身价未知，无法比较续约与出售的经济性")
    else:
        recommendation = "compare_offers"
        reasons.append("年龄/能力处于中间区间，建议同时评估续约与出售报价")

    confidence = "high" if snapshot.contract_end is not None and market_value is not None else "low"
    return {
        "save_id": save_id,
        "instance_id": instance_id,
        "player": {
            "name": instance.player.full_name if instance.player else None,
            "age": age,
            "ca": ca,
            "pa": snapshot.pa,
            "wage": wage,
            "market_value": market_value,
            "contract_end": snapshot.contract_end.isoformat() if snapshot.contract_end else None,
            "months_remaining": months,
        },
        "reference_date": today.isoformat(),
        "recommendation": recommendation,
        "reasons": reasons,
        "confidence": confidence,
        "renew": {
            "current_wage": wage,
            "estimated_new_wage": None,
            "note": "续约工资需在游戏内谈判；本工具不虚构新工资数字",
        },
        "sale": {
            "market_value": market_value,
            "valuation": valuation,
        },
        "cost_difference": {
            "state": "unknown",
            "reason": "新合同工资未知，无法给出确定的续约/出售成本差",
        },
        "squad_context": {"median_ca": median_ca, "club": overview.get("club")},
        "algorithm_version": ALGORITHM_VERSION,
        "generated_at": iso(utcnow()),
        "note": "只提供方向与证据，不自动报价或签约。",
    }
