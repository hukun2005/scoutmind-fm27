"""V4.4.1 结构化交易条款（V6.6：只读原始数据，不再参与 AI 学习）。

条款独立存储，未知金额/比例保持 NULL。本模块把已导入的 ``transfer_history`` 与其
费用组成规范化为 ``transfer_clauses``，并提供原始条款历史查询。

V6.6 起不再计算俱乐部条款偏好；历史条款只用于审计与只读查询，不进入任何学习或
方案比例计算。

重要：来源未提供条款时，不生成默认值；不得把“没有记录”当成“没有该条款”。
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Any, Iterable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Transfer, TransferClause, TransferFeeComponent

FIXED_FEE = "FIXED_FEE"
UPFRONT = "UPFRONT"
INSTALLMENT = "INSTALLMENT"
ADDON = "ADDON"
APPEARANCE_BONUS = "APPEARANCE_BONUS"
GOAL_BONUS = "GOAL_BONUS"
ASSIST_BONUS = "ASSIST_BONUS"
NATIONAL_TEAM_BONUS = "NATIONAL_TEAM_BONUS"
SELL_ON_PERCENTAGE = "SELL_ON_PERCENTAGE"
LOAN_FEE = "LOAN_FEE"
WAGE_CONTRIBUTION = "WAGE_CONTRIBUTION"
OPTION_TO_BUY = "OPTION_TO_BUY"
OBLIGATION_TO_BUY = "OBLIGATION_TO_BUY"
OTHER = "OTHER"

CLAUSE_TYPES = (
    FIXED_FEE,
    UPFRONT,
    INSTALLMENT,
    ADDON,
    APPEARANCE_BONUS,
    GOAL_BONUS,
    ASSIST_BONUS,
    NATIONAL_TEAM_BONUS,
    SELL_ON_PERCENTAGE,
    LOAN_FEE,
    WAGE_CONTRIBUTION,
    OPTION_TO_BUY,
    OBLIGATION_TO_BUY,
    OTHER,
)

_CONDITIONAL_TYPES = {
    ADDON,
    APPEARANCE_BONUS,
    GOAL_BONUS,
    ASSIST_BONUS,
    NATIONAL_TEAM_BONUS,
    SELL_ON_PERCENTAGE,
    OPTION_TO_BUY,
}

_TYPE_ALIASES = {
    "fixed": FIXED_FEE,
    "base": FIXED_FEE,
    "base_fee": FIXED_FEE,
    "upfront": UPFRONT,
    "installment": INSTALLMENT,
    "instalment": INSTALLMENT,
    "addon": ADDON,
    "add_on": ADDON,
    "appearance": APPEARANCE_BONUS,
    "goals": GOAL_BONUS,
    "goal": GOAL_BONUS,
    "assist": ASSIST_BONUS,
    "assists": ASSIST_BONUS,
    "national_team": NATIONAL_TEAM_BONUS,
    "sell_on": SELL_ON_PERCENTAGE,
    "sell_on_pct": SELL_ON_PERCENTAGE,
    "loan": LOAN_FEE,
    "loan_fee": LOAN_FEE,
    "wage": WAGE_CONTRIBUTION,
    "wage_contribution": WAGE_CONTRIBUTION,
    "option": OPTION_TO_BUY,
    "obligation": OBLIGATION_TO_BUY,
}


def normalize_clause_type(raw: str | None) -> str:
    key = (raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    return _TYPE_ALIASES.get(key, raw.strip().upper() if raw else OTHER)


def is_conditional(clause_type: str) -> bool:
    return clause_type in _CONDITIONAL_TYPES


def _dedupe_key(
    transfer_id: int | None,
    clause_type: str,
    amount: float | None,
    percentage: float | None,
    raw: str | None,
) -> str:
    payload = "|".join(
        [
            str(transfer_id or "-"),
            clause_type,
            "" if amount is None else f"{amount:.2f}",
            "" if percentage is None else f"{percentage:.4f}",
            (raw or "").strip(),
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:40]


def upsert_clause(
    session: Session,
    save_id: int,
    *,
    transfer_id: int | None,
    clause_type: str,
    amount: float | None = None,
    currency: str | None = None,
    percentage: float | None = None,
    trigger_condition: str | None = None,
    payment_due_date: date | None = None,
    payment_schedule: str | None = None,
    mandatory: bool = False,
    conditional: bool | None = None,
    source: str = "import",
    confidence: float | None = None,
    verification_status: str = "IMPORTED",
    raw_value: str | None = None,
    evidence: dict[str, Any] | None = None,
) -> TransferClause | None:
    """幂等写入一条条款；无金额且无百分比且无条件信息时不写空壳。"""
    if amount is None and percentage is None and not trigger_condition:
        return None
    key = _dedupe_key(transfer_id, clause_type, amount, percentage, raw_value)
    existing = session.scalar(
        select(TransferClause).where(TransferClause.fm_save_id == save_id, TransferClause.dedupe_key == key)
    )
    if existing is not None:
        return existing
    clause = TransferClause(
        fm_save_id=save_id,
        transfer_id=transfer_id,
        clause_type=clause_type,
        amount=amount,
        currency=currency,
        percentage=percentage,
        trigger_condition=trigger_condition,
        payment_due_date=payment_due_date,
        payment_schedule=payment_schedule,
        mandatory=mandatory,
        conditional=is_conditional(clause_type) if conditional is None else conditional,
        source=source,
        confidence=confidence,
        verification_status=verification_status,
        raw_value=raw_value,
        evidence_json=json.dumps(evidence or {}, ensure_ascii=False, sort_keys=True),
        dedupe_key=key,
    )
    session.add(clause)
    return clause


def sync_from_components(session: Session, save_id: int) -> dict[str, Any]:
    """把历史交易与费用组成同步为结构化条款（幂等）。"""
    created = 0
    transfers = session.scalars(select(Transfer).where(Transfer.fm_save_id == save_id)).all()
    by_id = {row.id: row for row in transfers}

    for transfer in transfers:
        currency = transfer.currency or "EUR"
        before = len(session.new)
        candidates = [
            (FIXED_FEE, transfer.base_fee, transfer.fee_raw, None, None),
            (SELL_ON_PERCENTAGE, None, None, transfer.sell_on_clause_pct, None),
            (LOAN_FEE, transfer.loan_fee, transfer.loan_fee_raw, None, None),
            (WAGE_CONTRIBUTION, transfer.wage_contribution, None, None, None),
            (ADDON, transfer.addons_potential, transfer.addons_raw, None, transfer.announcement_date),
        ]
        for clause_type, amount, raw, percentage, due in candidates:
            upsert_clause(
                session,
                save_id,
                transfer_id=transfer.id,
                clause_type=clause_type,
                amount=amount,
                currency=currency,
                percentage=percentage,
                payment_due_date=due,
                source=transfer.source or "import",
                confidence=transfer.confidence,
                verification_status="IMPORTED" if transfer.source else "UNKNOWN",
                raw_value=raw,
            )
        created += len(session.new) - before
    session.flush()

    component_ids = [row.id for row in transfers]
    components: Iterable[TransferFeeComponent] = []
    if component_ids:
        components = session.scalars(
            select(TransferFeeComponent).where(TransferFeeComponent.transfer_id.in_(component_ids))
        ).all()
    for component in components:
        transfer = by_id.get(component.transfer_id)
        if transfer is None:
            continue
        before = len(session.new)
        upsert_clause(
            session,
            save_id,
            transfer_id=transfer.id,
            clause_type=normalize_clause_type(component.component_type),
            amount=component.amount,
            currency=transfer.currency or "EUR",
            trigger_condition=component.condition,
            payment_due_date=component.due_date,
            payment_schedule=component.payment_schedule,
            source=component.source or transfer.source or "import",
            confidence=component.confidence,
            verification_status="IMPORTED" if component.source else "UNKNOWN",
            raw_value=component.condition,
        )
        created += len(session.new) - before
    session.commit()
    return {"created": created, "transfers": len(transfers), "components": len(list(components))}


def clause_counts(session: Session, save_id: int) -> dict[str, Any]:
    rows = session.execute(
        select(TransferClause.clause_type, func.count())
        .where(TransferClause.fm_save_id == save_id)
        .group_by(TransferClause.clause_type)
    ).all()
    by_type = {str(clause_type): int(count) for clause_type, count in rows}
    return {"total": sum(by_type.values()), "by_type": by_type}


def clause_history(
    session: Session, save_id: int, *, clause_type: str | None = None, limit: int = 100
) -> list[dict[str, Any]]:
    stmt = select(TransferClause).where(TransferClause.fm_save_id == save_id)
    if clause_type:
        stmt = stmt.where(TransferClause.clause_type == clause_type)
    stmt = stmt.order_by(TransferClause.created_at.desc()).limit(limit)
    return [
        {
            "transfer_id": row.transfer_id,
            "clause_type": row.clause_type,
            "amount": row.amount,
            "currency": row.currency,
            "percentage": row.percentage,
            "trigger_condition": row.trigger_condition,
            "mandatory": row.mandatory,
            "conditional": row.conditional,
            "source": row.source,
            "confidence": row.confidence,
            "verification_status": row.verification_status,
        }
        for row in session.scalars(stmt)
    ]
