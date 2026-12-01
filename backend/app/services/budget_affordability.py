"""V4.4.6 P0-3 引援预算模型（转会预算 + 工资预算独立判断）。

预算必须分成四类，禁止简单相加当成“成交价”：

* 即时压力：首付款 / 立即支付的固定费用 / 签字费 / 即时工资；
* 确定的未来支出：已约定的分期付款；
* 条件性支出：出场、进球、助攻、国家队奖金等；
* 潜在长期负担：二转分成、买断、其他未来风险。

工资预算必须**独立**判断：转会费可负担不代表工资可负担，反之亦然。只有转会预算、
工资预算与必要成本都满足时才返回 ``AFFORDABLE``；缺少其中任一证据时返回
``CONDITIONAL``，未知预算/币种分别返回 ``UNKNOWN_BUDGET`` / ``UNKNOWN_CURRENCY``。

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
TRANSFER_FEE_UNAFFORDABLE = "TRANSFER_FEE_UNAFFORDABLE"
WAGE_UNAFFORDABLE = "WAGE_UNAFFORDABLE"
BOTH_UNAFFORDABLE = "BOTH_UNAFFORDABLE"
CONDITIONAL = "CONDITIONAL"
UNKNOWN_BUDGET = "UNKNOWN_BUDGET"
UNKNOWN_CURRENCY = "UNKNOWN_CURRENCY"
INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"

# 兼容 V4.4.3 调用方：OVER_BUDGET 等价于“转会费超出预算”。
OVER_BUDGET = TRANSFER_FEE_UNAFFORDABLE

STATUSES = (
    AFFORDABLE,
    TRANSFER_FEE_UNAFFORDABLE,
    WAGE_UNAFFORDABLE,
    BOTH_UNAFFORDABLE,
    CONDITIONAL,
    UNKNOWN_BUDGET,
    UNKNOWN_CURRENCY,
    INSUFFICIENT_EVIDENCE,
)

PRESSURE_LOW = "LOW"
PRESSURE_MEDIUM = "MEDIUM"
PRESSURE_HIGH = "HIGH"
PRESSURE_UNKNOWN = "UNKNOWN"

WAGE_OK = "OK"
WAGE_OVER = "OVER"
WAGE_UNKNOWN = "UNKNOWN"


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
    committed_wage: float | None = None,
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
            {
                "rate_source": None,
                "committed_wage": committed_wage,
                "note": "无可靠汇率来源，跨币种不换算；工资预算与转会预算独立判断",
            },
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


def _committed_wage(snapshot: RecruitmentBudgetSnapshot) -> float | None:
    try:
        detail = json.loads(snapshot.detail_json or "{}")
    except (TypeError, ValueError):
        return None
    value = detail.get("committed_wage")
    return float(value) if value is not None else None


def _pressure(ratio: float | None) -> str:
    if ratio is None:
        return PRESSURE_UNKNOWN
    if ratio >= 0.9:
        return PRESSURE_HIGH
    if ratio >= 0.6:
        return PRESSURE_MEDIUM
    return PRESSURE_LOW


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
    wage_committed: float | None = None,
    snapshot: RecruitmentBudgetSnapshot | None = None,
) -> dict[str, Any]:
    """分别判断转会预算与工资预算，再合并为一个明确状态。

    ``wage_cost`` 与 ``wage_budget`` 使用同一周期（默认为赛季/年薪）；调用方必须保证
    口径一致，本模块不做周期换算，避免把周薪当月薪。
    """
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
        "fee_budget": {"status": "UNKNOWN", "available": None, "committed": None, "remaining": None},
        "wage_budget": {
            "status": WAGE_UNKNOWN,
            "budget": None,
            "committed": None,
            "cost": wage_cost,
            "remaining": None,
        },
        "status": UNKNOWN_BUDGET,
        "fee_status": "UNKNOWN",
        "wage_status": WAGE_UNKNOWN,
        "pressure": PRESSURE_UNKNOWN,
        "warnings": [],
        "note": "条件性奖金与潜在条款不计入确定支出，也不能被当作已经发生的费用。",
    }
    if snapshot is None or (snapshot.total_budget is None and snapshot.wage_budget is None):
        result["warnings"].append("当前存档没有预算数据，也未提供用户预算；无法判断可负担性。")
        return result

    result["budget"] = {
        "total": snapshot.total_budget,
        "available": snapshot.available_total,
        "wage_budget": snapshot.wage_budget,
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

    if fixed_fee is None and installments_total is None and wage_cost is None:
        result["status"] = INSUFFICIENT_EVIDENCE
        result["warnings"].append("转会费与工资都未知，无法判断可负担性。")
        return result

    committed = (buckets.immediate or 0) + (buckets.future_certain or 0)
    available = snapshot.available_total if snapshot.available_total is not None else snapshot.total_budget
    fee_over = False
    fee_known = fixed_fee is not None or installments_total is not None
    if fee_known and available is not None:
        result["fee_budget"] = {
            "status": "OK",
            "available": round(available, 2),
            "committed": round(committed, 2),
            "remaining": round(available - committed, 2),
        }
        fee_over = committed > available
        if fee_over:
            result["fee_budget"]["status"] = "OVER"
            result["over_by"] = round(committed - available, 2)
    result["committed_total"] = round(committed, 2)

    existing_wage = wage_committed if wage_committed is not None else _committed_wage(snapshot)
    wage_over = False
    wage_known = wage_cost is not None and snapshot.wage_budget is not None
    if wage_known:
        total_wage = round(float(existing_wage or 0) + float(wage_cost or 0), 2)
        remaining = round(float(snapshot.wage_budget) - total_wage, 2)
        wage_over = remaining < 0
        result["wage_budget"] = {
            "status": WAGE_OVER if wage_over else WAGE_OK,
            "budget": snapshot.wage_budget,
            "committed": existing_wage,
            "cost": wage_cost,
            "total": total_wage,
            "remaining": remaining,
        }

    result["fee_status"] = "OVER" if fee_over else ("OK" if fee_known and available is not None else "UNKNOWN")
    result["wage_status"] = result["wage_budget"]["status"]

    if fee_over and wage_over:
        result["status"] = BOTH_UNAFFORDABLE
    elif fee_over:
        result["status"] = TRANSFER_FEE_UNAFFORDABLE
    elif wage_over:
        result["status"] = WAGE_UNAFFORDABLE
    elif not fee_known:
        result["status"] = INSUFFICIENT_EVIDENCE
    elif not wage_known:
        result["status"] = CONDITIONAL
        result["warnings"].append("工资预算或球员工资未知，不能确认工资可负担。")
    else:
        potential_total = (buckets.conditional or 0) + (buckets.potential or 0)
        remaining = float(result["fee_budget"]["remaining"] or 0)
        if potential_total > remaining:
            result["status"] = CONDITIONAL
            result["warnings"].append("固定费用可负担，但条件性/潜在条款会超过剩余预算。")
        else:
            result["status"] = AFFORDABLE
            result["remaining"] = result["fee_budget"]["remaining"]

    if available:
        result["pressure"] = _pressure(committed / float(available) if available > 0 else 1.0)

    if buckets.immediate is not None and available is not None and buckets.immediate > available:
        result["warnings"].append("首付款已超过可用预算，即使分期也无法立即完成。")
    if buckets.conditional:
        result["warnings"].append("存在条件性支出；未触发前不应计入确定成本。")
    if wage_over:
        result["warnings"].append("工资预算不足：即使转会费可负担，也无法满足球员工资要求。")
    return result
