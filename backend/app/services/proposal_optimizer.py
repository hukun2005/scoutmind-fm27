"""V6.6 规则化转会条款方案生成与决策反馈。

V6.6 产品决策：

* **完全停止**从历史成交条款推导分期比例、附加奖金比例、二转分成、租借费比例或
  工资承担比例；
* 方案由确定性规则模板生成，输入为球员身价、真实可用的成交价格参考、合同剩余时间、
  用户预算 / 工资预算与谈判目标；
* 五种结构（永久、分期、固定+奖金、租借+买断选项、租借+强制买断）全部保留；
* 三档谈判方案（A 低风险 / B 平衡 / C 高竞争力）保留，但不虚构卖方接受概率；
* 未知金额保持 NULL，绝不补 0；潜在支出与确定支出严格分开；
* 决策反馈只记录用户采纳/拒绝与**已确认**的真实成交金额，不回流为条款学习样本。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    DecisionRecord,
    PlayerInstance,
    PlayerSnapshot,
    TransferProposal,
)
from . import budget_affordability, club_profiles, game_clock, market_knowledge

ALGORITHM_VERSION = "v6.6-rule-based"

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

RECOMMENDATION_BASIS = "RULE_BASED_TEMPLATE"
CONFIDENCE_SOURCE = "RULE_BASED"
HISTORICAL_CLAUSE_LEARNING = "DISABLED"

NegotiationGoal = Literal["balanced", "minimize_upfront", "maximize_acceptance"]
NEGOTIATION_GOALS: tuple[str, ...] = ("balanced", "minimize_upfront", "maximize_acceptance")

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


@dataclass(frozen=True)
class ClauseRuleTemplate:
    """规则化条款模板：集中管理、可配置、可测试。

    所有比例都是**规则默认值**，不是从历史条款学习得到的统计值。
    """

    installment_share: float = 0.5
    addon_share: float = 0.15
    sell_on_percentage: float = 10.0
    loan_fee_ratio: float = 0.1
    wage_contribution_share: float = 0.5
    installment_count: int = 3
    max_installment_share: float = 0.8
    max_addon_share: float = 0.5
    max_loan_fee_ratio: float = 0.3

    def payload(self) -> dict[str, Any]:
        return asdict(self)


DEFAULT_RULE_TEMPLATE = ClauseRuleTemplate()


def _clamp(value: float, low: float = 0.05, high: float = 0.95) -> float:
    return max(low, min(high, float(value)))


def _months_between(start, end) -> int:  # noqa: ANN001 - date-like
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if end.day < start.day:
        months -= 1
    return months


def _contract_months(session: Session, save_id: int, instance: PlayerInstance, snapshot: PlayerSnapshot | None) -> int | None:
    if snapshot is None or snapshot.contract_end is None:
        return None
    base = snapshot.game_date or game_clock.trusted_date(session, save_id)
    if base is None:
        return None
    return _months_between(base, snapshot.contract_end)


def _rule_ratios(
    template: ClauseRuleTemplate,
    *,
    negotiation_goal: NegotiationGoal,
    budget_pressure: str,
    contract_months: int | None,
) -> dict[str, float]:
    """根据预算压力、谈判目标与合同剩余时间调整规则参数（确定性，无历史条款输入）。"""
    installment_share = template.installment_share
    addon_share = template.addon_share
    loan_fee_ratio = template.loan_fee_ratio

    if negotiation_goal == "minimize_upfront":
        installment_share += 0.2
        loan_fee_ratio = min(loan_fee_ratio, template.max_loan_fee_ratio)
    elif negotiation_goal == "maximize_acceptance":
        installment_share -= 0.1
        addon_share += 0.05

    if budget_pressure == budget_affordability.PRESSURE_HIGH:
        installment_share += 0.1

    # 合同临近到期：卖方议价能力下降，压低条件性奖金占比。
    if contract_months is not None and contract_months <= 12:
        addon_share -= 0.05

    return {
        "installment_share": min(_clamp(installment_share), template.max_installment_share),
        "addon_share": min(_clamp(addon_share), template.max_addon_share),
        "loan_fee_ratio": min(_clamp(loan_fee_ratio), template.max_loan_fee_ratio),
        "wage_contribution_share": _clamp(template.wage_contribution_share),
    }


def _dedupe_key(save_id: int, instance_id: int, structure: str, fee: float | None) -> str:
    payload = f"{save_id}|{instance_id}|{structure}|{'' if fee is None else round(fee, 2)}|{ALGORITHM_VERSION}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:40]


def _player_fee_basis(session: Session, save_id: int, instance: PlayerInstance) -> dict[str, Any]:
    """估值基准：优先真实成交中位数，其次球员身价；两者都不是成交价承诺。"""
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


def _applicability(structure_type: str, contract_months: int | None) -> tuple[bool, str | None]:
    if structure_type in (STRUCTURE_LOAN_WITH_OPTION, STRUCTURE_LOAN_WITH_OBLIGATION):
        if contract_months is not None and contract_months <= 3:
            return False, "合同剩余不足 3 个月，租借结构无法覆盖有效租期"
    return True, None


def _structures(
    fee: float | None,
    ratios: dict[str, float],
    *,
    contract_months: int | None,
    template: ClauseRuleTemplate,
) -> list[dict[str, Any]]:
    if fee is None:
        return []
    installment_share = ratios["installment_share"]
    addon_share = ratios["addon_share"]
    loan_fee_ratio = ratios["loan_fee_ratio"]
    upfront_share = 1.0 - installment_share
    fixed_share = 1.0 - addon_share
    # 二次转会分成只在合同仍有较长剩余、卖方有议价能力时作为可选条款。
    sell_on_pct = template.sell_on_percentage if contract_months is None or contract_months > 12 else None
    installment_amount = round(fee * installment_share, 2)
    return [
        {
            "structure": STRUCTURE_PERMANENT,
            "fixed_fee": fee,
            "upfront_fee": fee,
            "installments_total": None,
            "installment_schedule": None,
            "conditional_amount": None,
            "potential_amount": None,
            "sell_on_percentage": sell_on_pct,
            "loan_fee": None,
            "buyout_amount": None,
            "wage_contribution_share": None,
            "certain_future_spend": 0.0,
            "potential_future_spend": 0.0,
            "ratios": {"upfront_share": 1.0},
        },
        {
            "structure": STRUCTURE_INSTALLMENTS,
            "fixed_fee": fee,
            "upfront_fee": round(fee * upfront_share, 2),
            "installments_total": installment_amount,
            "installment_schedule": {
                "count": template.installment_count,
                "amount_per_installment": round(installment_amount / template.installment_count, 2),
                "note": f"剩余 {installment_amount} 分 {template.installment_count} 期支付；为确定未来支出。",
            },
            "conditional_amount": None,
            "potential_amount": None,
            "sell_on_percentage": sell_on_pct,
            "loan_fee": None,
            "buyout_amount": None,
            "wage_contribution_share": None,
            "certain_future_spend": installment_amount,
            "potential_future_spend": 0.0,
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
            "installment_schedule": None,
            "conditional_amount": round(fee * addon_share, 2),
            "potential_amount": None,
            "sell_on_percentage": sell_on_pct,
            "loan_fee": None,
            "buyout_amount": None,
            "wage_contribution_share": None,
            "certain_future_spend": 0.0,
            "potential_future_spend": 0.0,
            "ratios": {"fixed_share": round(fixed_share, 4), "addon_share": round(addon_share, 4)},
        },
        {
            "structure": STRUCTURE_LOAN_WITH_OPTION,
            "fixed_fee": None,
            "upfront_fee": round(fee * loan_fee_ratio, 2),
            "installments_total": None,
            "installment_schedule": None,
            "conditional_amount": None,
            "potential_amount": fee,
            "sell_on_percentage": None,
            "loan_fee": round(fee * loan_fee_ratio, 2),
            "buyout_amount": fee,
            "wage_contribution_share": ratios["wage_contribution_share"],
            "certain_future_spend": 0.0,
            "potential_future_spend": fee,
            "ratios": {"loan_fee_ratio": round(loan_fee_ratio, 4)},
        },
        {
            "structure": STRUCTURE_LOAN_WITH_OBLIGATION,
            "fixed_fee": None,
            "upfront_fee": round(fee * loan_fee_ratio, 2),
            "installments_total": None,
            "installment_schedule": None,
            "conditional_amount": None,
            "potential_amount": None,
            "sell_on_percentage": None,
            "loan_fee": round(fee * loan_fee_ratio, 2),
            "buyout_amount": round(fee * (1 - loan_fee_ratio), 2),
            "wage_contribution_share": ratios["wage_contribution_share"],
            "certain_future_spend": round(fee * (1 - loan_fee_ratio), 2),
            "potential_future_spend": 0.0,
            "ratios": {"loan_fee_ratio": round(loan_fee_ratio, 4)},
        },
    ]


def _rationale(
    structure: dict[str, Any],
    *,
    ratios: dict[str, float],
    basis: dict[str, Any],
    negotiation_goal: NegotiationGoal,
    contract_months: int | None,
) -> list[str]:
    structure_type = structure["structure"]
    items: list[str] = []
    if basis["basis"] == "market_knowledge":
        items.append("估值基准来自本存档同位置真实成交中位数，不是玩家身价。")
    elif basis["basis"] == "market_value":
        items.append("当前缺少足够的真实成交样本，估值基准为球员身价，仅作为谈判起点。")
    if structure_type == STRUCTURE_INSTALLMENTS:
        items.append(
            f"按规则模板将 {round(ratios['installment_share'] * 100)}% 费用转为分期，降低即时现金流压力。"
        )
    elif structure_type == STRUCTURE_FEE_PLUS_ADDONS:
        items.append(
            f"按规则模板将 {round(ratios['addon_share'] * 100)}% 费用设为条件性奖金，触发前不计入确定成本。"
        )
    elif structure_type == STRUCTURE_LOAN_WITH_OPTION:
        items.append("先以租借降低本窗支出，买断为潜在支出，是否执行取决于租借表现。")
    elif structure_type == STRUCTURE_LOAN_WITH_OBLIGATION:
        items.append("租借费较低，但强制买断构成确定的未来支出，需要确认后续预算。")
    else:
        items.append("一次性付清固定费用，结构最简单、卖方最容易接受。")
    if negotiation_goal == "minimize_upfront":
        items.append("谈判目标为压低首付款：提高分期占比。")
    elif negotiation_goal == "maximize_acceptance":
        items.append("谈判目标为提高接受度：降低分期占比并提高条件性奖金。")
    if contract_months is not None and contract_months <= 12:
        items.append(f"球员合同剩余约 {contract_months} 个月，卖方议价能力下降，条件性奖金被下调。")
    return items


def _risks(
    structure: dict[str, Any],
    *,
    affordability: dict[str, Any],
    basis: dict[str, Any],
    evidence_support: str,
) -> list[str]:
    unaffordable = {
        budget_affordability.TRANSFER_FEE_UNAFFORDABLE,
        budget_affordability.BOTH_UNAFFORDABLE,
    }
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
    if structure.get("sell_on_percentage"):
        risks.append("二次转会分成会减少未来出售收益，属于非现金但真实的机会成本")
    return risks


def generate_proposals(
    session: Session,
    save_id: int,
    instance_id: int,
    *,
    budget: float | None = None,
    currency: str = "EUR",
    wage_budget: float | None = None,
    negotiation_goal: NegotiationGoal = "balanced",
    template: ClauseRuleTemplate | None = None,
    persist: bool = True,
) -> dict[str, Any]:
    if negotiation_goal not in NEGOTIATION_GOALS:
        raise ValueError(f"unsupported negotiation_goal: {negotiation_goal}")
    instance = session.get(PlayerInstance, instance_id)
    if instance is None or instance.fm_save_id != save_id:
        raise ValueError(f"player instance {instance_id} not in save {save_id}")

    rule_template = template or DEFAULT_RULE_TEMPLATE
    basis = _player_fee_basis(session, save_id, instance)
    snapshot_row = session.get(PlayerSnapshot, instance.latest_snapshot_id) if instance.latest_snapshot_id else None
    contract_months = _contract_months(session, save_id, instance, snapshot_row)

    if budget is not None or wage_budget is not None:
        budget_snapshot = budget_affordability.record_budget_snapshot(
            session, save_id, total_budget=budget, currency=currency, wage_budget=wage_budget
        )
    else:
        budget_snapshot = budget_affordability.latest_budget(session, save_id)

    profile = club_profiles.get_profile(session, save_id, instance.club_id) if instance.club_id else {}
    seller_sample = int((profile or {}).get("seller_profile", {}).get("deals") or 0) if profile else 0
    evidence_support = (
        "HIGH" if seller_sample >= 20 else "MEDIUM" if seller_sample >= 8 else "LOW" if seller_sample else "NONE"
    )

    # 先用预算压力占位，生成结构后再按第一版可负担性重新计算规则比例。
    initial_ratios = _rule_ratios(
        rule_template,
        negotiation_goal=negotiation_goal,
        budget_pressure=budget_affordability.PRESSURE_UNKNOWN,
        contract_months=contract_months,
    )
    proposals: list[dict[str, Any]] = []
    preview = _structures(basis["fee"], initial_ratios, contract_months=contract_months, template=rule_template)
    pressure = budget_affordability.PRESSURE_UNKNOWN
    if preview:
        probe = budget_affordability.assess_affordability(
            session,
            save_id,
            fixed_fee=preview[0]["fixed_fee"],
            currency=basis["currency"] or currency,
            upfront_fee=preview[0]["upfront_fee"],
            snapshot=budget_snapshot,
        )
        pressure = probe.get("pressure", pressure)
    ratios = _rule_ratios(
        rule_template,
        negotiation_goal=negotiation_goal,
        budget_pressure=pressure,
        contract_months=contract_months,
    )

    for structure in _structures(basis["fee"], ratios, contract_months=contract_months, template=rule_template):
        applicable, reason = _applicability(structure["structure"], contract_months)
        affordability = budget_affordability.assess_affordability(
            session,
            save_id,
            fixed_fee=structure["fixed_fee"],
            currency=basis["currency"] or currency,
            upfront_fee=structure["upfront_fee"],
            installments_total=(
                structure["installments_total"]
                if structure["installments_total"] is not None
                else structure.get("buyout_amount")
                if structure["structure"] == STRUCTURE_LOAN_WITH_OBLIGATION
                else None
            ),
            conditional_amount=structure["conditional_amount"],
            potential_amount=structure["potential_amount"],
            snapshot=budget_snapshot,
        )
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
        risks = _risks(structure, affordability=affordability, basis=basis, evidence_support=evidence_support)
        if not applicable and reason:
            risks.append(reason)
        proposal = {
            "structure_type": structure["structure"],
            "structure_label": STRUCTURE_LABELS[structure["structure"]],
            "plan_band": _STRUCTURE_BANDS[structure["structure"]],
            "applicable": applicable,
            "not_applicable_reason": reason,
            "fixed_fee": structure["fixed_fee"],
            "upfront_fee": structure["upfront_fee"],
            "installments_total": structure["installments_total"],
            "installment_schedule": structure["installment_schedule"],
            "conditional_amount": structure["conditional_amount"],
            "potential_amount": structure["potential_amount"],
            "sell_on_percentage": structure.get("sell_on_percentage"),
            "loan_fee": structure.get("loan_fee"),
            "buyout_amount": structure.get("buyout_amount"),
            "wage_contribution_share": structure.get("wage_contribution_share"),
            "certain_future_spend": structure.get("certain_future_spend"),
            "potential_future_spend": structure.get("potential_future_spend"),
            "structure_ratios": structure.get("ratios"),
            "structure_basis": RECOMMENDATION_BASIS,
            "currency": basis["currency"],
            "budget_pressure": affordability["pressure"],
            "affordability": affordability,
            "budget_impact": affordability.get("buckets"),
            "evidence_support": evidence_support,
            "negotiation_difficulty": difficulty,
            "confidence": CONFIDENCE_SOURCE,
            "confidence_source": CONFIDENCE_SOURCE,
            "recommendation_basis": RECOMMENDATION_BASIS,
            "historical_clause_learning": HISTORICAL_CLAUSE_LEARNING,
            "rationale": _rationale(
                structure,
                ratios=ratios,
                basis=basis,
                negotiation_goal=negotiation_goal,
                contract_months=contract_months,
            ),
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
            row.future_certain_amount = structure.get("certain_future_spend")
            row.conditional_amount = structure["conditional_amount"]
            row.potential_amount = structure["potential_amount"]
            row.currency = basis["currency"]
            row.budget_pressure = affordability["pressure"]
            row.evidence_support = evidence_support
            row.negotiation_difficulty = difficulty
            row.confidence = CONFIDENCE_SOURCE
            row.risks_json = json.dumps(risks, ensure_ascii=False)
            row.basis_json = json.dumps(
                {
                    "basis": basis,
                    "structure_basis": RECOMMENDATION_BASIS,
                    "historical_clause_learning": HISTORICAL_CLAUSE_LEARNING,
                    "rule_template": rule_template.payload(),
                    "rule_ratios": ratios,
                    "negotiation_goal": negotiation_goal,
                },
                ensure_ascii=False,
                sort_keys=True,
            )
    if persist:
        session.commit()

    return {
        "save_id": save_id,
        "player_instance_id": instance_id,
        "club_id": instance.club_id,
        "fee_basis": basis,
        "contract_remaining_months": contract_months,
        "negotiation_goal": negotiation_goal,
        "budget": (
            {
                "total": budget_snapshot.total_budget,
                "currency": budget_snapshot.currency,
                "available": budget_snapshot.available_total,
                "wage_budget": budget_snapshot.wage_budget,
                "is_user_input": budget_snapshot.is_user_input,
            }
            if budget_snapshot
            else None
        ),
        "proposals": proposals,
        "plans": _pick_plans(proposals),
        "recommendation_basis": RECOMMENDATION_BASIS,
        "historical_clause_learning": HISTORICAL_CLAUSE_LEARNING,
        "confidence_source": CONFIDENCE_SOURCE,
        "rule_template": rule_template.payload(),
        "algorithm_version": ALGORITHM_VERSION,
        "note": (
            "根据球员情况、俱乐部预算及交易目标生成的规则化条款建议。"
            "不提供卖方接受概率，不把潜在支出当作确定支出，也不把建议方案当作已发生的真实合同。"
        ),
    }


def _pick_plans(proposals: list[dict[str, Any]]) -> dict[str, Any]:
    """A 低风险 / B 平衡 / C 高竞争力：按结构属性挑选，不虚构接受概率。"""
    usable = [row for row in proposals if row.get("applicable", True)]
    by_band: dict[str, dict[str, dict[str, Any]]] = {
        PLAN_LOW_RISK: {},
        PLAN_BALANCED: {},
        PLAN_HIGH_COMMITMENT: {},
    }
    for proposal in usable:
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

    def _detail(band: str, label: str, proposal: dict[str, Any] | None) -> dict[str, Any] | None:
        if proposal is None:
            return None
        return {
            "band": band,
            "label": label,
            "structure_type": proposal["structure_type"],
            "why": proposal["rationale"],
            "budget_impact": proposal["budget_impact"],
            "seller_attractiveness": _seller_attractiveness(proposal["structure_type"]),
            "risks": proposal["risks"],
            "optional_clauses": _optional_clauses(proposal),
            "certain_spend": proposal["upfront_fee"],
            "potential_spend": proposal["conditional_amount"] or proposal["potential_amount"],
            "note": "卖方吸引力为定性判断，不提供数值接受概率。",
        }

    return {
        "low_risk": low,
        "balanced": balanced,
        "high_competitiveness": high,
        "details": {
            "low_risk": _detail(PLAN_LOW_RISK, "A 低风险方案", low),
            "balanced": _detail(PLAN_BALANCED, "B 平衡方案", balanced),
            "high_competitiveness": _detail(PLAN_HIGH_COMMITMENT, "C 高竞争力方案", high),
        },
        "note": "三档方案来自同一规则模板；没有合适结构时为 null，不用模板补齐。",
    }


def _seller_attractiveness(structure_type: str) -> str:
    return {
        STRUCTURE_PERMANENT: "卖方通常最易接受：费用确定、无需承担分期或条件风险。",
        STRUCTURE_INSTALLMENTS: "中等：总价确定，但卖方需承担分期付款的时间风险。",
        STRUCTURE_FEE_PLUS_ADDONS: "中等偏低：固定费用下降，卖方需承担奖金不触发的风险。",
        STRUCTURE_LOAN_WITH_OPTION: "偏低：卖方面临买断不执行、球员回归的风险。",
        STRUCTURE_LOAN_WITH_OBLIGATION: "较高：买断为强制义务，但卖方需接受延后收款。",
    }[structure_type]


def _optional_clauses(proposal: dict[str, Any]) -> list[str]:
    optional: list[str] = []
    if proposal.get("structure_type") in (STRUCTURE_INSTALLMENTS, STRUCTURE_FEE_PLUS_ADDONS):
        optional.append("分期期数 / 奖金触发条件可按俱乐部惯例调整")
    if proposal.get("sell_on_percentage"):
        optional.append("二次转会分成比例可谈判，属于可选条款")
    if proposal.get("structure_type") in (STRUCTURE_LOAN_WITH_OPTION, STRUCTURE_LOAN_WITH_OBLIGATION):
        optional.append("工资承担比例与买断金额可谈判")
    return optional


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
    """记录 AI 建议 → 用户是否采纳 → 真实结果。

    边界（V6.6）：

    * 只有 ``outcome == "completed"`` 且用户提供金额时，``actual_fee`` 才写入；
    * ``actual_terms`` 只作为决策审计快照保存，**不会**转成条款学习样本；
    * AI 方案本身永远不回写真实交易账本。
    """
    if session.get(PlayerInstance, instance_id) is None:
        raise ValueError(f"player instance {instance_id} not found")
    confirmed_fee = actual_fee if outcome == "completed" else None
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
    record.outcome_amount = confirmed_fee
    record.recommendation_json = json.dumps(
        {
            "structure_type": structure_type,
            "actual_terms": actual_terms or {},
            "note": note,
            "recommendation_basis": RECOMMENDATION_BASIS,
            "historical_clause_learning": HISTORICAL_CLAUSE_LEARNING,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    session.commit()
    return {
        "decision_id": record.id,
        "status": record.status,
        "outcome": record.outcome,
        "outcome_amount": record.outcome_amount,
        "note": "采纳不等于成交；只有用户确认的 completed 金额才进入评估，条款不会回流为学习样本。",
    }
