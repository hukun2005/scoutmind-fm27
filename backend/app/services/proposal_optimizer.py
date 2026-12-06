"""V4.4.4 / V4.4.6 AI 交易方案优化与决策反馈。

* 生成多种结构（永久、分期、固定+奖金、租借+买断、租借+强制买断）；
* 结构比例优先来自本存档真实交易样本（分期比例、奖金比例、租借比例、租借费比例、
  工资承担比例），样本不足时才退回默认模板，并明确标记 ``DEFAULT_TEMPLATE``；
* 每种结构分别展示首付款、确定未来支出、条件性支出、潜在费用与工资成本；
* 方案接受概率**不**伪装成真实概率，只给出定性难度与历史支持程度；
* 决策反馈写入 ``DecisionRecord``，AI 预测不会回流成真实交易样本。
"""

from __future__ import annotations

import hashlib
import json
import statistics
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    DecisionRecord,
    PlayerInstance,
    PlayerSnapshot,
    Transfer,
    TransferClause,
    TransferProposal,
)
from . import budget_affordability, club_profiles, market_knowledge

ALGORITHM_VERSION = "v4.4.6"

STRUCTURE_PERMANENT = "PERMANENT"
STRUCTURE_INSTALLMENTS = "INSTALLMENTS"
STRUCTURE_FEE_PLUS_ADDONS = "FEE_PLUS_ADDONS"
STRUCTURE_LOAN_WITH_OPTION = "LOAN_WITH_OPTION"
STRUCTURE_LOAN_WITH_OBLIGATION = "LOAN_WITH_OBLIGATION"

STRUCTURE_LABELS = {
    STRUCTURE_PERMANENT: "普通永久转会",
    STRUCTURE_INSTALLMENTS: "分期付款",
    STRUCTURE_FEE_PLUS_ADDONS: "固定费用 + 附加奖金",
    STRUCTURE_LOAN_WITH_OPTION: "租借 + 买断选项",
    STRUCTURE_LOAN_WITH_OBLIGATION: "租借 + 强制买断",
}

# 与俱乐部画像一致：少于 8 笔就只算推断，不冒充该俱乐部的真实行为。
MIN_STRUCTURE_SAMPLE = 8

# 默认模板只在没有样本时使用，并且会被标记为 DEFAULT_TEMPLATE / LOW_CONFIDENCE。
_DEFAULT_RATIOS = {
    "installments_share": 0.5,
    "addon_share": 0.15,
    "sell_on_share": 0.0,
    "loan_share": 0.2,
    "loan_fee_ratio": 0.1,
    "wage_contribution_share": 0.5,
}

BASIS_OBSERVED = "OBSERVED"
BASIS_MIXED = "MIXED"
BASIS_DEFAULT = "DEFAULT_TEMPLATE"

PLAN_LOW_RISK = "LOW_RISK"
PLAN_BALANCED = "BALANCED"
PLAN_HIGH_COMMITMENT = "HIGH_COMMITMENT"

_STRUCTURE_BANDS = {
    STRUCTURE_PERMANENT: PLAN_BALANCED,
    STRUCTURE_INSTALLMENTS: PLAN_BALANCED,
    STRUCTURE_FEE_PLUS_ADDONS: PLAN_BALANCED,
    STRUCTURE_LOAN_WITH_OPTION: PLAN_LOW_RISK,
    STRUCTURE_LOAN_WITH_OBLIGATION: PLAN_HIGH_COMMITMENT,
}


def _metric(name: str, value: float | None, sample: int) -> dict[str, Any]:
    if sample >= MIN_STRUCTURE_SAMPLE and value is not None:
        return {"value": round(float(value), 4), "sample": sample, "basis": BASIS_OBSERVED}
    return {
        "value": _DEFAULT_RATIOS[name],
        "sample": sample,
        "basis": BASIS_DEFAULT,
    }


def _structure_evidence(session: Session, save_id: int) -> dict[str, Any]:
    """从本存档真实交易推导付款结构偏好；没有样本时返回默认模板。"""
    rows = session.scalars(
        select(Transfer).where(Transfer.fm_save_id == save_id, Transfer.status == "completed")
    ).all()
    permanent = [row for row in rows if row.transfer_type != "loan" and (row.base_fee or 0) > 0]
    loans = [row for row in rows if row.transfer_type == "loan"]
    ids = [row.id for row in rows]

    installment_ids: set[int] = set()
    if ids:
        installment_ids = {
            int(transfer_id)
            for transfer_id in session.scalars(
                select(TransferClause.transfer_id).where(
                    TransferClause.fm_save_id == save_id,
                    TransferClause.transfer_id.in_(ids),
                    TransferClause.clause_type.in_(("INSTALLMENT", "OBLIGATION_TO_BUY")),
                )
            ).all()
            if transfer_id is not None
        }

    fee_sample = len(permanent)
    installment_share = (
        sum(1 for row in permanent if row.id in installment_ids) / fee_sample if fee_sample else None
    )
    addon_share = (
        sum(1 for row in permanent if (row.addons_potential or 0) > 0) / fee_sample if fee_sample else None
    )
    sell_on_share = (
        sum(1 for row in permanent if row.sell_on_clause_pct is not None) / fee_sample if fee_sample else None
    )
    loan_sample = len(loans)
    loan_share = len(loans) / len(rows) if rows else None
    loan_ratios = [
        float(row.loan_fee) / float(row.base_fee)
        for row in loans
        if row.loan_fee and row.base_fee and row.base_fee > 0
    ]
    wage_share = (
        sum(1 for row in loans if row.wage_contribution is not None) / loan_sample if loan_sample else None
    )

    metrics = {
        "installments_share": _metric("installments_share", installment_share, fee_sample),
        "addon_share": _metric("addon_share", addon_share, fee_sample),
        "sell_on_share": _metric("sell_on_share", sell_on_share, fee_sample),
        "loan_share": _metric("loan_share", loan_share, len(rows)),
        "loan_fee_ratio": _metric(
            "loan_fee_ratio", statistics.median(loan_ratios) if loan_ratios else None, len(loan_ratios)
        ),
        "wage_contribution_share": _metric("wage_contribution_share", wage_share, loan_sample),
    }
    observed = sum(1 for value in metrics.values() if value["basis"] == BASIS_OBSERVED)
    if observed == 0:
        basis = BASIS_DEFAULT
    elif observed == len(metrics):
        basis = BASIS_OBSERVED
    else:
        basis = BASIS_MIXED
    def _samples(rows: list[Transfer], limit: int = 5) -> list[dict[str, Any]]:
        return [
            {
                "transfer_id": row.id,
                "source_record_id": row.source_record_id,
                "transfer_date": row.transfer_date.isoformat() if row.transfer_date else None,
                "transfer_type": row.transfer_type,
                "base_fee": row.base_fee,
                "currency": row.currency_original,
            }
            for row in rows[:limit]
        ]

    return {
        "metrics": metrics,
        "basis": basis,
        "fee_sample": fee_sample,
        "loan_sample": loan_sample,
        "sample_evidence": {
            "permanent": _samples(permanent),
            "loans": _samples(loans),
            "clause_transfer_ids": sorted(installment_ids)[:5],
        },
        "note": "结构比例来自本存档已完成交易；样本不足的指标退回默认模板并标注。",
    }


def _clamp(value: float) -> float:
    return max(0.05, min(0.95, float(value)))


def _dedupe_key(save_id: int, instance_id: int, structure: str, fee: float | None) -> str:
    payload = f"{save_id}|{instance_id}|{structure}|{'' if fee is None else round(fee, 2)}|{ALGORITHM_VERSION}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:40]


def _player_fee_basis(session: Session, save_id: int, instance: PlayerInstance) -> dict[str, Any]:
    snapshot = session.get(PlayerSnapshot, instance.latest_snapshot_id) if instance.latest_snapshot_id else None
    group = None
    if snapshot is not None:
        from ..ingestion.attributes import position_group

        group = position_group(snapshot.position or instance.position)
    baseline = market_knowledge.market_baseline(session, save_id, {"position_group": group})
    if baseline.get("sample_size", 0) >= 8 and baseline.get("median") is not None:
        return {
            "fee": float(baseline["median"]),
            "currency": baseline.get("currency"),
            "basis": "market_knowledge",
            "sample": baseline["sample_size"],
            "confidence": baseline.get("confidence", "low"),
        }
    value = snapshot.market_value if snapshot is not None else None
    if value is not None:
        return {
            "fee": float(value),
            "currency": "EUR",
            "basis": "market_value",
            "sample": 0,
            "confidence": "ESTIMATED",
        }
    return {"fee": None, "currency": None, "basis": "unknown", "sample": 0, "confidence": "UNKNOWN"}


def _structures(fee: float | None, evidence: dict[str, Any]) -> list[dict[str, Any]]:
    if fee is None:
        return []
    metrics = evidence["metrics"]
    installment_share = _clamp(metrics["installments_share"]["value"])
    addon_share = _clamp(metrics["addon_share"]["value"])
    loan_fee_ratio = _clamp(metrics["loan_fee_ratio"]["value"])
    sell_on_metric = metrics["sell_on_share"]
    sell_on_pct = (
        round(float(sell_on_metric["value"]) * 100, 2)
        if sell_on_metric["basis"] == BASIS_OBSERVED and sell_on_metric["value"]
        else None
    )
    upfront_share = _clamp(1.0 - installment_share)
    fixed_share = _clamp(1.0 - addon_share)
    return [
        {
            "structure": STRUCTURE_PERMANENT,
            "fixed_fee": fee,
            "upfront_fee": fee,
            "installments_total": None,
            "conditional_amount": None,
            "potential_amount": None,
            "sell_on_percentage": sell_on_pct,
            "ratios": {"upfront_share": 1.0},
        },
        {
            "structure": STRUCTURE_INSTALLMENTS,
            "fixed_fee": fee,
            "upfront_fee": round(fee * upfront_share, 2),
            "installments_total": round(fee * installment_share, 2),
            "conditional_amount": None,
            "potential_amount": None,
            "sell_on_percentage": None,
            "ratios": {
                "upfront_share": round(upfront_share, 4),
                "installments_share": round(installment_share, 4),
            },
        },
        {
            "structure": STRUCTURE_FEE_PLUS_ADDONS,
            "fixed_fee": round(fee * fixed_share, 2),
            "upfront_fee": round(fee * fixed_share, 2),
            "installments_total": None,
            "conditional_amount": round(fee * addon_share, 2),
            "potential_amount": None,
            "sell_on_percentage": None,
            "ratios": {"fixed_share": round(fixed_share, 4), "addon_share": round(addon_share, 4)},
        },
        {
            "structure": STRUCTURE_LOAN_WITH_OPTION,
            "fixed_fee": None,
            "upfront_fee": round(fee * loan_fee_ratio, 2),
            "installments_total": None,
            "conditional_amount": None,
            "potential_amount": fee,
            "sell_on_percentage": None,
            "ratios": {"loan_fee_ratio": round(loan_fee_ratio, 4)},
        },
        {
            "structure": STRUCTURE_LOAN_WITH_OBLIGATION,
            "fixed_fee": round(fee * (1 - loan_fee_ratio), 2),
            "upfront_fee": round(fee * loan_fee_ratio, 2),
            "installments_total": round(fee * (1 - loan_fee_ratio), 2),
            "conditional_amount": None,
            "potential_amount": None,
            "sell_on_percentage": None,
            "ratios": {"loan_fee_ratio": round(loan_fee_ratio, 4)},
        },
    ]


def generate_proposals(
    session: Session,
    save_id: int,
    instance_id: int,
    *,
    budget: float | None = None,
    currency: str = "EUR",
    persist: bool = True,
) -> dict[str, Any]:
    instance = session.get(PlayerInstance, instance_id)
    if instance is None or instance.fm_save_id != save_id:
        raise ValueError(f"player instance {instance_id} not in save {save_id}")

    basis = _player_fee_basis(session, save_id, instance)
    snapshot = None
    if budget is not None:
        snapshot = budget_affordability.record_budget_snapshot(
            session, save_id, total_budget=budget, currency=currency
        )
    else:
        snapshot = budget_affordability.latest_budget(session, save_id)

    profile = club_profiles.get_profile(session, save_id, instance.club_id) if instance.club_id else {}
    structure_evidence = _structure_evidence(session, save_id)
    proposals: list[dict[str, Any]] = []
    for structure in _structures(basis["fee"], structure_evidence):
        affordability = budget_affordability.assess_affordability(
            session,
            save_id,
            fixed_fee=structure["fixed_fee"],
            currency=basis["currency"] or currency,
            upfront_fee=structure["upfront_fee"],
            installments_total=structure["installments_total"],
            conditional_amount=structure["conditional_amount"],
            potential_amount=structure["potential_amount"],
            snapshot=snapshot,
        )
        evidence_support = "NONE"
        seller_sample = (profile or {}).get("seller_profile", {}).get("deals") if profile else 0
        if seller_sample:
            evidence_support = "HIGH" if seller_sample >= 20 else "MEDIUM" if seller_sample >= 8 else "LOW"
        unaffordable = {
            budget_affordability.TRANSFER_FEE_UNAFFORDABLE,
            budget_affordability.BOTH_UNAFFORDABLE,
        }
        unknown = {
            budget_affordability.UNKNOWN_BUDGET,
            budget_affordability.UNKNOWN_CURRENCY,
            budget_affordability.INSUFFICIENT_EVIDENCE,
        }
        difficulty = (
            "UNKNOWN"
            if affordability["status"] in unknown
            else "HIGH"
            if affordability["status"] in unaffordable
            else "MEDIUM"
            if evidence_support == "NONE"
            else "LOW"
        )
        risks: list[str] = []
        if affordability["status"] in unaffordable:
            risks.append(f"超出转会预算 {affordability.get('over_by')}")
        if affordability["status"] == budget_affordability.WAGE_UNAFFORDABLE:
            risks.append("工资预算不足")
        if structure["conditional_amount"]:
            risks.append("附加奖金为条件性支出，未触发前不计入确定成本")
        if structure["potential_amount"]:
            risks.append("买断费用为潜在支出，是否执行取决于租借表现或约定条件")
        if basis["basis"] == "market_value":
            risks.append("基准来自球员身价，不是历史成交价")
        if evidence_support == "NONE":
            risks.append("目标俱乐部缺少已验证交易样本，方案只能算推断")
        if structure_evidence["basis"] == BASIS_DEFAULT:
            risks.append("本存档缺少付款结构样本，比例来自默认模板（LOW_CONFIDENCE）")
        structure_basis = structure_evidence["basis"]
        confidence = (
            "DERIVED"
            if basis["basis"] == "market_knowledge" and structure_basis == BASIS_OBSERVED
            else "LOW_CONFIDENCE"
            if structure_basis == BASIS_DEFAULT
            else "INFERRED"
        )
        proposal = {
            "structure_type": structure["structure"],
            "structure_label": STRUCTURE_LABELS[structure["structure"]],
            "plan_band": _STRUCTURE_BANDS[structure["structure"]],
            "fixed_fee": structure["fixed_fee"],
            "upfront_fee": structure["upfront_fee"],
            "installments_total": structure["installments_total"],
            "conditional_amount": structure["conditional_amount"],
            "potential_amount": structure["potential_amount"],
            "sell_on_percentage": structure.get("sell_on_percentage"),
            "structure_ratios": structure.get("ratios"),
            "structure_basis": structure_basis,
            "currency": basis["currency"],
            "budget_pressure": affordability["pressure"],
            "affordability": affordability,
            "evidence_support": evidence_support,
            "negotiation_difficulty": difficulty,
            "confidence": confidence,
            "risks": risks,
            "basis": basis,
        }
        proposals.append(proposal)

        if persist:
            key = _dedupe_key(save_id, instance_id, structure["structure"], basis["fee"])
            row = session.scalar(
                select(TransferProposal).where(
                    TransferProposal.fm_save_id == save_id,
                    TransferProposal.dedupe_key == key,
                )
            )
            if row is None:
                row = TransferProposal(
                    fm_save_id=save_id,
                    player_instance_id=instance_id,
                    structure_type=structure["structure"],
                    dedupe_key=key,
                )
                session.add(row)
            row.target_club_id = instance.club_id
            row.upfront_fee = structure["upfront_fee"]
            row.fixed_fee = structure["fixed_fee"]
            row.installments_total = structure["installments_total"]
            row.future_certain_amount = (
                (structure["upfront_fee"] or 0) + (structure["installments_total"] or 0)
                if structure["upfront_fee"] is not None or structure["installments_total"] is not None
                else None
            )
            row.conditional_amount = structure["conditional_amount"]
            row.potential_amount = structure["potential_amount"]
            row.currency = basis["currency"]
            row.budget_pressure = affordability["pressure"]
            row.evidence_support = evidence_support
            row.negotiation_difficulty = difficulty
            row.confidence = proposal["confidence"]
            row.risks_json = json.dumps(risks, ensure_ascii=False)
            row.basis_json = json.dumps(
                {**basis, "structure_basis": structure_basis}, ensure_ascii=False, sort_keys=True
            )
    if persist:
        session.commit()

    return {
        "save_id": save_id,
        "player_instance_id": instance_id,
        "club_id": instance.club_id,
        "fee_basis": basis,
        "budget": (
            {
                "total": snapshot.total_budget,
                "currency": snapshot.currency,
                "available": snapshot.available_total,
                "is_user_input": snapshot.is_user_input,
            }
            if snapshot
            else None
        ),
        "proposals": proposals,
        "plans": _pick_plans(proposals),
        "structure_evidence": structure_evidence,
        "algorithm_version": ALGORITHM_VERSION,
        "note": "方案接受概率不提供数值；难度是基于历史证据的定性判断，不构成成交承诺。",
    }


def _pick_plans(proposals: list[dict[str, Any]]) -> dict[str, Any]:
    """A 低风险 / B 平衡 / C 高竞争力：按结构属性挑选，不虚构接受概率。"""
    by_band: dict[str, dict[str, dict[str, Any]]] = {
        PLAN_LOW_RISK: {},
        PLAN_BALANCED: {},
        PLAN_HIGH_COMMITMENT: {},
    }
    for proposal in proposals:
        by_band.setdefault(proposal["plan_band"], {})[proposal["structure_type"]] = proposal

    def _pick(band: str, preferred: tuple[str, ...]) -> dict[str, Any] | None:
        options = by_band.get(band, {})
        for structure in preferred:
            if structure in options:
                return options[structure]
        return next(iter(options.values()), None)

    low = _pick(PLAN_LOW_RISK, (STRUCTURE_LOAN_WITH_OPTION,))
    balanced = _pick(PLAN_BALANCED, (STRUCTURE_INSTALLMENTS, STRUCTURE_PERMANENT))
    high = _pick(PLAN_HIGH_COMMITMENT, (STRUCTURE_LOAN_WITH_OBLIGATION,))
    if high is None:
        high = _pick(PLAN_BALANCED, (STRUCTURE_FEE_PLUS_ADDONS,))
    return {
        "low_risk": low,
        "balanced": balanced,
        "high_competitiveness": high,
        "note": "三档方案来自同一证据集；没有合适结构时为 null，不用模板补齐。",
    }


def record_decision_feedback(
    session: Session,
    save_id: int,
    *,
    instance_id: int,
    structure_type: str,
    adopted: bool,
    outcome: str | None = None,
    actual_fee: float | None = None,
    actual_terms: dict[str, Any] | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """记录 AI 建议 → 用户是否采纳 → 真实结果；未确认的结果保持 NULL。"""
    if session.get(PlayerInstance, instance_id) is None:
        raise ValueError(f"player instance {instance_id} not found")
    dedupe = hashlib.sha256(
        f"{save_id}|{instance_id}|{structure_type}|feedback".encode("utf-8")
    ).hexdigest()[:40]
    record = session.scalar(select(DecisionRecord).where(DecisionRecord.dedupe_key == dedupe))
    if record is None:
        record = DecisionRecord(
            fm_save_id=save_id,
            kind="transfer_proposal",
            subject_type="player",
            subject_id=instance_id,
            direction="buy",
            action=structure_type,
            dedupe_key=dedupe,
            source="proposal_optimizer",
        )
        session.add(record)
    record.status = "adopted" if adopted else "rejected"
    record.outcome = outcome  # 仅写真实结果；None 表示尚未确认
    record.outcome_amount = actual_fee
    record.recommendation_json = json.dumps(
        {"structure_type": structure_type, "actual_terms": actual_terms or {}, "note": note},
        ensure_ascii=False,
        sort_keys=True,
    )
    session.commit()
    return {
        "decision_id": record.id,
        "status": record.status,
        "outcome": record.outcome,
        "outcome_amount": record.outcome_amount,
        "note": "AI 预测不会回流为真实交易样本；只有用户确认的结果才进入评估。",
    }
