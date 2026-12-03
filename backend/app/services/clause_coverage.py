"""V4.5.4 转会条款覆盖与支付结果报告。

核心原则：**没有记录 ≠ 没有条款**。

每个条款类型都返回一个明确状态：

* ``READ_COMPLETE``：存档/导入提供了可读原值；
* ``CONFIRMED_NONE``：来源明确说明"无此条款"（需要显式证据）；
* ``TERMS_INACCESSIBLE``：数据源不提供该条款字段（例如尚未接入的存档区段）；
* ``TERMS_PARTIAL``：有记录但缺少金额/比例/来源，无法完整解释；
* ``TERMS_UNKNOWN``：没有任何证据，保持未知。

支付结果只在存档真实提供触发/支付数据时返回 AVAILABLE；否则返回 NOT_AVAILABLE，
绝不用 AI 预测值冒充实际支付。
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Transfer, TransferClause, TransferFeeComponent
from .currency.constants import (
    CLAUSE_CONFIRMED_NONE,
    CLAUSE_READ_COMPLETE,
    CLAUSE_TERMS_INACCESSIBLE,
    CLAUSE_TERMS_PARTIAL,
    CLAUSE_TERMS_UNKNOWN,
)
from .transfer_ledger_adapter import capabilities

#: 任务书要求的条款目录。``types`` 为空表示当前数据模型还没有对应字段。
CLAUSE_CATALOG: tuple[dict[str, Any], ...] = (
    {"key": "base_fee", "label": "基础转会费", "types": ("FIXED_FEE", "UPFRONT")},
    {"key": "loan_fee", "label": "租借费用", "types": ("LOAN_FEE",)},
    {"key": "loan_monthly_fee", "label": "租借月费（出场/未出场）", "types": ("LOAN_MONTHLY_FEE",)},
    {"key": "wage_contribution", "label": "工资承担比例", "types": ("WAGE_CONTRIBUTION",)},
    {"key": "installments", "label": "分期付款", "types": ("INSTALLMENT",)},
    {"key": "installment_count", "label": "分期数量", "types": ("INSTALLMENT",)},
    {"key": "installment_schedule", "label": "分期时间", "types": ("INSTALLMENT",)},
    {"key": "obligation_to_buy", "label": "强制买断", "types": ("OBLIGATION_TO_BUY",)},
    {"key": "option_to_buy", "label": "可选买断", "types": ("OPTION_TO_BUY",)},
    {"key": "appearance_bonus", "label": "出场次数费用", "types": ("APPEARANCE_BONUS",)},
    {"key": "league_appearance_bonus", "label": "联赛出场费用", "types": ()},
    {"key": "national_team_bonus", "label": "国家队出场费用", "types": ("NATIONAL_TEAM_BONUS",)},
    {"key": "goal_bonus", "label": "进球费用", "types": ("GOAL_BONUS",)},
    {"key": "assist_bonus", "label": "助攻费用", "types": ("ASSIST_BONUS",)},
    {"key": "trophy_bonus", "label": "奖杯及成绩奖金", "types": ()},
    {"key": "sell_on_percentage", "label": "二次转会分成", "types": ("SELL_ON_PERCENTAGE",)},
    {"key": "profit_percentage", "label": "利润分成", "types": ()},
    {"key": "other_addons", "label": "其他附加条款", "types": ("ADDON", "OTHER")},
    {"key": "extra_bonus_unverified", "label": "附加奖励（结构已读、语义未校准）", "types": ("EXTRA_BONUS",)},
)


def _clause_status(rows: list[TransferClause], *, source_supports_clauses: bool, transfers: int) -> dict[str, Any]:
    if not rows:
        if transfers == 0:
            status = CLAUSE_TERMS_UNKNOWN
            reason = "存档中没有交易记录，无法评估条款"
        elif source_supports_clauses:
            status = CLAUSE_TERMS_UNKNOWN
            reason = "来源未提供该条款；保持未知，不能推断为没有条款"
        else:
            status = CLAUSE_TERMS_INACCESSIBLE
            reason = "当前数据源不包含该条款字段"
        return {"status": status, "readable": 0, "rows": 0, "reason": reason}

    readable = [
        row
        for row in rows
        if row.amount is not None or row.percentage is not None or (row.raw_value or "").strip()
    ]
    verified = [
        row for row in readable if str(row.verification_status).upper() in {"VERIFIED", "IMPORTED", "CONFIRMED"}
    ]
    explicit_none = [
        row for row in rows if str(row.verification_status).upper() == "CONFIRMED_NONE"
    ]
    if explicit_none and not readable:
        return {
            "status": CLAUSE_CONFIRMED_NONE,
            "readable": 0,
            "rows": len(rows),
            "reason": "来源显式说明不存在该条款",
        }
    if verified:
        return {
            "status": CLAUSE_READ_COMPLETE,
            "readable": len(verified),
            "rows": len(rows),
            "reason": "已读取到可验证的条款原值",
        }
    if readable:
        return {
            "status": CLAUSE_TERMS_PARTIAL,
            "readable": len(readable),
            "rows": len(rows),
            "reason": "存在条款记录但来源/验证不完整",
        }
    return {
        "status": CLAUSE_TERMS_PARTIAL,
        "readable": 0,
        "rows": len(rows),
        "reason": "条款记录存在但金额/比例/原值均缺失",
    }


def clause_coverage(db: Session, save_id: int) -> dict[str, Any]:
    caps = capabilities(db)
    transfers = int(
        db.scalar(select(func.count()).select_from(Transfer).where(Transfer.fm_save_id == save_id)) or 0
    )
    rows = list(
        db.scalars(select(TransferClause).where(TransferClause.fm_save_id == save_id))
    )
    by_type: dict[str, list[TransferClause]] = {}
    for row in rows:
        by_type.setdefault(str(row.clause_type), []).append(row)

    # transfer_history 自带基础转会费/租借费/二转分成等字段，因此有交易就说明
    # "来源支持这些字段"，只是本次没有读到条款记录 —— 状态必须是 UNKNOWN 而非 INACCESSIBLE。
    source_supports_clauses = (
        bool(rows) or transfers > 0 or bool(caps.get("ledger_module")) or bool(caps.get("forensics_module"))
    )
    items: list[dict[str, Any]] = []
    for item in CLAUSE_CATALOG:
        types = item["types"]
        if not types:
            status = {
                "status": CLAUSE_TERMS_INACCESSIBLE,
                "readable": 0,
                "rows": 0,
                "reason": "当前数据模型没有该条款字段",
            }
        else:
            matched = [row for clause_type in types for row in by_type.get(clause_type, [])]
            status = _clause_status(matched, source_supports_clauses=source_supports_clauses, transfers=transfers)
        items.append({**item, **status, "source_types": list(types)})

    counts = Counter(item["status"] for item in items)
    if transfers == 0:
        overall = CLAUSE_TERMS_UNKNOWN
    elif counts[CLAUSE_READ_COMPLETE] >= max(1, len(items) // 2):
        overall = CLAUSE_READ_COMPLETE
    elif counts[CLAUSE_TERMS_PARTIAL] or counts[CLAUSE_READ_COMPLETE]:
        overall = CLAUSE_TERMS_PARTIAL
    elif counts[CLAUSE_TERMS_INACCESSIBLE] == len(items):
        overall = CLAUSE_TERMS_INACCESSIBLE
    else:
        overall = CLAUSE_TERMS_UNKNOWN

    return {
        "save_id": save_id,
        "overall_status": overall,
        "transfers": transfers,
        "clause_rows": len(rows),
        "status_counts": {key: int(value) for key, value in counts.items()},
        "items": items,
        "capabilities": caps,
        "note": "没有条款记录不等于没有条款；TERMS_UNKNOWN 必须保持未知。",
    }


def payment_outcomes(db: Session, save_id: int) -> dict[str, Any]:
    """实际支付/条款触发结果：只有真实数据可用时才报告可用。"""
    caps = capabilities(db)
    outcome_rows = 0
    if caps.get("clause_outcomes"):
        from sqlalchemy import text

        outcome_rows = int(
            db.execute(
                text("SELECT COUNT(*) FROM transfer_clause_outcomes WHERE fm_save_id = :save_id"),
                {"save_id": save_id},
            ).scalar()
            or 0
        )
        if outcome_rows:
            return {
                "save_id": save_id,
                "status": "AVAILABLE",
                "source": "transfer_clause_outcomes",
                "outcome_rows": outcome_rows,
                "detail": "已检测到 PR #57 条款结果表，按账本口径读取；不由 AI 填充。",
                "predictions_separated": True,
            }

    components = dict(
        db.execute(
            select(TransferFeeComponent.status, func.count())
            .join(Transfer, Transfer.id == TransferFeeComponent.transfer_id)
            .where(Transfer.fm_save_id == save_id)
            .group_by(TransferFeeComponent.status)
        ).all()
    )
    paid_states = {"paid", "partial", "completed", "settled"}
    actual_paid = sum(int(count) for status, count in components.items() if str(status).lower() in paid_states)
    return {
        "save_id": save_id,
        "status": (
            "PARTIAL"
            if actual_paid
            else ("EMPTY" if caps.get("clause_outcomes") else "NOT_AVAILABLE")
        ),
        "source": "transfer_fee_components",
        "outcome_rows": outcome_rows,
        "component_status_counts": {str(key): int(value) for key, value in components.items()},
        "actual_paid_components": actual_paid,
        "trigger_counts": {},
        "detail": (
            "条款结果表没有真实记录，费用组成也缺少支付状态；不得用 AI 预测值冒充实际支付。"
            if not actual_paid
            else "仅部分费用组成带有真实支付状态，其余保持未知；条款结果表没有记录。"
        ),
        "predictions_separated": True,
    }


def clause_preferences_payload(db: Session, save_id: int, club_id: int) -> dict[str, Any]:
    from .transfer_clauses import club_clause_preferences

    return {
        "seller": club_clause_preferences(db, save_id, club_id, side="seller"),
        "buyer": club_clause_preferences(db, save_id, club_id, side="buyer"),
    }


__all__ = ["CLAUSE_CATALOG", "clause_coverage", "clause_preferences_payload", "payment_outcomes"]
