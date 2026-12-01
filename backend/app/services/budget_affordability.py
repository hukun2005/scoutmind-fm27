"""V4.4.3 引援预算模型。

预算必须分成四类，禁止简单相加当成“成交价”：

* 即时压力：首付款 / 立即支付的固定费用 / 签字费 / 即时工资；
* 确定的未来支出：已约定的分期付款；
* 条件性支出：出场、进球、助攻、国家队奖金等；
* 潜在长期负担：二转分成、买断、其他未来风险。

未知金额保持 NULL；没有可靠汇率时不做跨币种换算，直接返回 UNKNOWN_CURRENCY。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import FmSave, RecruitmentBudgetSnapshot
from ..utils import utcnow

AFFORDABLE = "AFFORDABLE"
OVER_BUDGET = "OVER_BUDGET"
UNKNOWN_BUDGET = "UNKNOWN_BUDGET"
UNKNOWN_CURRENCY = "UNKNOWN_CURRENCY"

PRESSURE_LOW = "LOW"
PRESSURE_MEDIUM = "MEDIUM"
PRESSURE_HIGH = "HIGH"
PRESSURE_UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class BudgetBuckets:
    immediate: float | None
    future_certain: float | None
    conditional: float | None
    potential: float | None

    def payload(self) -> dict[str, Any]:
        return {
            "immediate": self.immediate,
            "future_certain": self.future_certain,
            "conditional": self.conditional,
            "potential": self.potential,
            "committed_total": (
                (self.immediate or 0) + (self.future_certain or 0)
                if self.immediate is not None or self.future_certain is not None
                else None
            ),
        }


def record_budget_snapshot(
    session: Session,
    save_id: int,
    *,
    total_budget: float | None,
    currency: str = "EUR",
    wage_budget: float | None = None,
    committed_immediate: float | None = None,
    source: str = "user_input",
    is_user_input: bool = True,
    game_date: date | None = None,
) -> RecruitmentBudgetSnapshot:
    """保存一次预算快照；未提供预算时保持 NULL，不写 0。"""
    available = None
    if total_budget is not None:
        available = round(float(total_budget) - float(committed_immediate or 0), 2)
    snapshot = RecruitmentBudgetSnapshot(
        fm_save_id=save_id,
        currency=(currency or "EUR").upper(),
        total_budget=total_budget,
        committed_immediate=committed_immediate,
        available_total=available,
        wage_budget=wage_budget,
        game_date=game_date,
        source=source,
        is_user_input=is_user_input,
        confidence="user_provided" if is_user_input else "unknown",
        detail_json=json.dumps(
            {"rate_source": None, "note": "无可靠汇率来源，跨币种不换算"},
            ensure_ascii=False,
        ),
    )
    session.add(snapshot)
    session.commit()
    return snapshot


def latest_budget(session: Session, save_id: int) -> RecruitmentBudgetSnapshot | None:
    return session.scalar(
        select(RecruitmentBudgetSnapshot)
        .where(RecruitmentBudgetSnapshot.fm_save_id == save_id)
        .order_by(RecruitmentBudgetSnapshot.created_at.desc())
        .limit(1)
    )


def build_buckets(
    *,
    fixed_fee: float | None,
    upfront_fee: float | None = None,
    installments_total: float | None = None,
    conditional_amount: float | None = None,
    potential_amount: float | None = None,
) -> BudgetBuckets:
    immediate = upfront_fee if upfront_fee is not None else fixed_fee
    future = installments_total
    if future is None and fixed_fee is not None and immediate is not None and fixed_fee >= immediate:
        future = round(fixed_fee - immediate, 2)
    return BudgetBuckets(
        immediate=immediate,
        future_certain=future,
        conditional=conditional_amount,
        potential=potential_amount,
    )


def assess_affordability(
    session: Session,
    save_id: int,
    *,
    fixed_fee: float | None,
    currency: str | None,
    upfront_fee: float | None = None,
    installments_total: float | None = None,
    conditional_amount: float | None = None,
    potential_amount: float | None = None,
    wage_cost: float | None = None,
    snapshot: RecruitmentBudgetSnapshot | None = None,
) -> dict[str, Any]:
    """判断一笔交易结构在当前预算下是否可承受。"""
    if session.get(FmSave, save_id) is None:
        raise ValueError(f"save {save_id} not found")
    snapshot = snapshot or latest_budget(session, save_id)
    buckets = build_buckets(
        fixed_fee=fixed_fee,
        upfront_fee=upfront_fee,
        installments_total=installments_total,
        conditional_amount=conditional_amount,
        potential_amount=potential_amount,
    )
    result: dict[str, Any] = {
        "save_id": save_id,
        "currency": currency,
        "buckets": buckets.payload(),
        "wage_cost": wage_cost,
        "budget": None,
        "status": UNKNOWN_BUDGET,
        "pressure": PRESSURE_UNKNOWN,
        "warnings": [],
        "note": "条件性奖金与潜在条款不计入确定支出，也不能被当作已经发生的费用。",
    }
    if snapshot is None or snapshot.total_budget is None:
        result["warnings"].append("当前存档没有预算数据，也未提供用户预算；无法判断可负担性。")
        return result

    result["budget"] = {
        "total": snapshot.total_budget,
        "available": snapshot.available_total,
        "currency": snapshot.currency,
        "source": snapshot.source,
        "is_user_input": snapshot.is_user_input,
    }
    budget_currency = (snapshot.currency or "EUR").upper()
    fee_currency = (currency or "").upper()
    if fee_currency and fee_currency != budget_currency:
        result["status"] = UNKNOWN_CURRENCY
        result["warnings"].append(
            f"交易币种 {fee_currency} 与预算币种 {budget_currency} 不同，且没有可靠汇率来源，不能换算。"
        )
        return result

    committed = (buckets.immediate or 0) + (buckets.future_certain or 0)
    available = snapshot.available_total if snapshot.available_total is not None else snapshot.total_budget
    result["committed_total"] = round(committed, 2)
    if available is None:
        result["status"] = UNKNOWN_BUDGET
        return result

    if committed > available:
        result["status"] = OVER_BUDGET
        result["over_by"] = round(committed - available, 2)
    else:
        result["status"] = AFFORDABLE
        result["remaining"] = round(available - committed, 2)

    ratio = committed / available if available > 0 else 1.0
    if ratio >= 0.9:
        result["pressure"] = PRESSURE_HIGH
    elif ratio >= 0.6:
        result["pressure"] = PRESSURE_MEDIUM
    else:
        result["pressure"] = PRESSURE_LOW

    if buckets.immediate is not None and available is not None and buckets.immediate > available:
        result["warnings"].append("首付款已超过可用预算，即使分期也无法立即完成。")
    if buckets.conditional:
        result["warnings"].append("存在条件性支出；未触发前不应计入确定成本。")
    return result
