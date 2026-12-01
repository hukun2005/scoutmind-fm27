"""V4.4.3 有限预算引援推荐。

不是按身价排序，而是综合阵容需求、能力/潜力、年龄、位置、交易难度、历史成交、
俱乐部画像与预算压力。价格一律区分来源：

* 历史成交统计 → ``basis=market_knowledge``；
* 球员身价 → ``basis=market_value``（ESTIMATED，**不是**成交价）；
* 无任何价格 → ``estimated_fixed_fee=None``。

未知的预算/币种不会补 0，而是返回对应 UNKNOWN 状态。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..analytics.recruitment import search_recruitment
from ..models import PlayerInstance, RecruitmentBudgetSnapshot, RecruitmentRecommendation
from . import budget_affordability, club_profiles, market_knowledge

ALGORITHM_VERSION = "v4.4.3"
_MIN_MARKET_SAMPLE = 8


def _dedupe_key(
    save_id: int, instance_id: int, snapshot: RecruitmentBudgetSnapshot | None, currency: str
) -> str:
    budget_part = (
        f"{snapshot.currency}:{snapshot.total_budget}" if snapshot and snapshot.total_budget is not None else "no-budget"
    )
    payload = f"{save_id}|{instance_id}|{budget_part}|{currency}|{ALGORITHM_VERSION}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:40]


def _market_fee_estimate(session: Session, save_id: int, item: dict[str, Any], season: str | None) -> dict[str, Any]:
    position_group = item.get("position_group")
    baseline = market_knowledge.market_baseline(
        session, save_id, {"season": season, "position_group": position_group}
    )
    if baseline.get("sample_size", 0) >= _MIN_MARKET_SAMPLE and baseline.get("median") is not None:
        return {
            "fee": float(baseline["median"]),
            "currency": baseline.get("currency"),
            "basis": "market_knowledge",
            "confidence": baseline.get("confidence", "low"),
            "evidence": {
                "sample_size": baseline["sample_size"],
                "p25": baseline.get("p25"),
                "p75": baseline.get("p75"),
                "baseline_source": baseline.get("baseline_source"),
            },
        }
    if item.get("market_value") is not None:
        return {
            "fee": float(item["market_value"]),
            "currency": "EUR",
            "basis": "market_value",
            "confidence": "ESTIMATED",
            "evidence": {"note": "身价不是成交价，仅用于预算粗估"},
        }
    return {"fee": None, "currency": None, "basis": "unknown", "confidence": "UNKNOWN", "evidence": {}}


_UNKNOWN_AFFORDABILITY = {
    budget_affordability.UNKNOWN_BUDGET,
    budget_affordability.UNKNOWN_CURRENCY,
    budget_affordability.INSUFFICIENT_EVIDENCE,
}
_UNAFFORDABLE = {
    budget_affordability.TRANSFER_FEE_UNAFFORDABLE,
    budget_affordability.BOTH_UNAFFORDABLE,
}


def _difficulty(item: dict[str, Any], profile: dict[str, Any], affordability: dict[str, Any]) -> str:
    if affordability.get("status") in _UNKNOWN_AFFORDABILITY:
        return "UNKNOWN"
    if affordability.get("status") in _UNAFFORDABLE:
        return "HIGH"
    if affordability.get("status") == budget_affordability.WAGE_UNAFFORDABLE:
        return "HIGH"
    seller_confidence = (profile.get("confidence_detail") or {}).get("seller", "none") if profile else "none"
    if seller_confidence == "high" and affordability.get("pressure") == budget_affordability.PRESSURE_LOW:
        return "LOW"
    if seller_confidence in {"medium", "high"}:
        return "MEDIUM"
    return "HIGH" if not profile or profile.get("sample_size", 0) == 0 else "MEDIUM"


def _recommend_structure(item: dict[str, Any], profile: dict[str, Any], pressure: str) -> str:
    seller = (profile or {}).get("seller_profile") or {}
    if pressure == budget_affordability.PRESSURE_HIGH:
        return "INSTALLMENTS"
    if (seller.get("sell_on_tendency") or 0) >= 0.3:
        return "FEE_PLUS_ADDONS"
    if item.get("contract_end") is None and pressure == budget_affordability.PRESSURE_UNKNOWN:
        return "PERMANENT"
    return "PERMANENT"


def recommend(
    session: Session,
    save_id: int,
    *,
    slot: str | None = None,
    position_group: str | None = None,
    max_age: int | None = None,
    budget: float | None = None,
    currency: str = "EUR",
    limit: int = 10,
    season: str | None = None,
    persist: bool = True,
) -> dict[str, Any]:
    """生成（并可选持久化）有限预算引援推荐。"""
    snapshot = None
    if budget is not None:
        snapshot = budget_affordability.record_budget_snapshot(
            session, save_id, total_budget=budget, currency=currency
        )
    else:
        snapshot = budget_affordability.latest_budget(session, save_id)

    search = search_recruitment(
        session,
        save_id,
        slot=slot,
        max_age=max_age,
        limit=max(limit * 3, limit),
    )
    items: list[dict[str, Any]] = []
    persisted = 0
    for candidate in search.get("items", []):
        player = candidate.get("player") or {}
        instance_id = int(player["instance_id"])
        if position_group and player.get("position_group") != position_group:
            continue
        fee = _market_fee_estimate(session, save_id, player, season)
        affordability = budget_affordability.assess_affordability(
            session,
            save_id,
            fixed_fee=fee["fee"],
            currency=fee["currency"] or currency,
            wage_cost=player.get("wage"),
            snapshot=snapshot,
        )
        profile = club_profiles.get_profile(session, save_id, int(player["club_id"])) if player.get("club_id") else {}
        difficulty = _difficulty(player, profile, affordability)
        pressure = affordability.get("pressure", budget_affordability.PRESSURE_UNKNOWN)
        structure = _recommend_structure(player, profile, pressure)
        reasons = [
            f"能力评分 {candidate.get('score')}（覆盖 {candidate.get('score_coverage')}）",
            f"位置 {player.get('position') or '未知'}，年龄 {player.get('age') if player.get('age') is not None else '未知'}",
        ]
        if fee["basis"] == "market_knowledge":
            reasons.append(f"参考同位置历史成交中位价 {fee['fee']}（样本 {fee['evidence'].get('sample_size')}）")
        elif fee["basis"] == "market_value":
            reasons.append("缺少足够历史成交样本，使用身价做预算粗估")
        risks: list[str] = []
        if affordability["status"] in _UNKNOWN_AFFORDABILITY:
            risks.append("缺少可用预算或币种不一致，无法确认可负担性")
        if affordability["status"] == budget_affordability.WAGE_UNAFFORDABLE:
            risks.append("工资预算不足，转会费可负担也无法完成签约")
        if affordability["status"] == budget_affordability.BOTH_UNAFFORDABLE:
            risks.append("转会费与工资都超出预算")
        if difficulty == "HIGH":
            risks.append("目标俱乐部历史样本显示成交难度较高")
        if fee["fee"] is None:
            risks.append("没有可用价格证据，费用未知")
        score = candidate.get("score")
        budget_penalty = 0.0
        if affordability["status"] in _UNAFFORDABLE:
            budget_penalty = 15.0
        elif affordability["status"] == budget_affordability.WAGE_UNAFFORDABLE:
            budget_penalty = 10.0
        elif pressure == budget_affordability.PRESSURE_HIGH:
            budget_penalty = 8.0
        final_score = round(float(score) - budget_penalty, 2) if score is not None else None
        item = {
            "player": player,
            "estimated_fixed_fee": fee["fee"],
            "currency": fee["currency"],
            "fee_basis": fee["basis"],
            "fee_confidence": fee["confidence"],
            "affordability": affordability,
            "transaction_difficulty": difficulty,
            "recommended_structure": structure,
            "budget_pressure": pressure,
            "score": final_score,
            "confidence": "DERIVED" if fee["basis"] == "market_knowledge" else "ESTIMATED",
            "reasons": reasons,
            "risks": risks,
            "evidence": {"market": fee["evidence"], "club_profile_sample": (profile or {}).get("sample_size", 0)},
        }
        items.append(item)

    items.sort(key=lambda row: (-(row["score"] or 0), int(row["player"]["instance_id"])))
    items = items[:limit]

    if persist:
        for item in items:
            instance_id = int(item["player"]["instance_id"])
            key = _dedupe_key(save_id, instance_id, snapshot, item["currency"] or currency)
            row = session.scalar(
                select(RecruitmentRecommendation).where(
                    RecruitmentRecommendation.fm_save_id == save_id,
                    RecruitmentRecommendation.dedupe_key == key,
                )
            )
            if row is None:
                row = RecruitmentRecommendation(
                    fm_save_id=save_id,
                    player_instance_id=instance_id,
                    dedupe_key=key,
                )
                session.add(row)
                persisted += 1
            row.target_club_id = item["player"].get("club_id")
            row.position_group = item["player"].get("position_group")
            row.age = item["player"].get("age")
            row.ca = item["player"].get("ca")
            row.pa = item["player"].get("pa")
            row.estimated_fixed_fee = item["estimated_fixed_fee"]
            row.currency = item["currency"]
            row.wage_estimate = item["player"].get("wage")
            row.transaction_difficulty = item["transaction_difficulty"]
            row.recommended_structure = item["recommended_structure"]
            row.budget_pressure = item["budget_pressure"]
            row.score = item["score"]
            row.confidence = item["confidence"]
            row.basis = item["fee_basis"]
            row.reasons_json = json.dumps(item["reasons"], ensure_ascii=False)
            row.risks_json = json.dumps(item["risks"], ensure_ascii=False)
            row.evidence_json = json.dumps(item["evidence"], ensure_ascii=False, sort_keys=True)
        session.commit()

    return {
        "save_id": save_id,
        "budget": (
            {
                "total": snapshot.total_budget,
                "currency": snapshot.currency,
                "available": snapshot.available_total,
                "source": snapshot.source,
                "is_user_input": snapshot.is_user_input,
            }
            if snapshot
            else None
        ),
        "budget_status": (
            "PROVIDED" if snapshot and snapshot.total_budget is not None else "UNKNOWN"
        ),
        "criteria": {"slot": slot, "position_group": position_group, "max_age": max_age, "season": season},
        "items": items,
        "persisted": persisted,
        "algorithm_version": ALGORITHM_VERSION,
        "warnings": (
            ["没有预算数据：可提供预算后重新计算；当前仅按能力排序。"]
            if snapshot is None or snapshot.total_budget is None
            else []
        ),
        "note": "预计费用来自历史成交或身价估算，不是当前报价；最终成交价以游戏内为准。",
    }
