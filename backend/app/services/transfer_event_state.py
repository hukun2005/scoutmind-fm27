"""V4.4.1 交易事件状态机。

合法转换（只允许向前，不允许把 AGREED 直接当 COMPLETED）：

    OBSERVED → CANDIDATE → AGREED → VERIFIED_COMPLETED / VERIFIED_LOAN / VERIFIED_FREE_TRANSFER
    任意状态 → CANCELLED / UNKNOWN / REVIEW_REQUIRED

每次转换写入 ``TransferLearningEvent``，保留变更前值、变更后值、来源、证据与可信度；
``learning_eligible`` 只有最终验证的完成/租借/自由转会才为真。
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import TransferLearningEvent

OBSERVED = "OBSERVED"
CANDIDATE = "CANDIDATE"
AGREED = "AGREED"
VERIFIED_COMPLETED = "VERIFIED_COMPLETED"
VERIFIED_LOAN = "VERIFIED_LOAN"
VERIFIED_FREE_TRANSFER = "VERIFIED_FREE_TRANSFER"
CANCELLED = "CANCELLED"
UNKNOWN = "UNKNOWN"
REVIEW_REQUIRED = "REVIEW_REQUIRED"

STATES = (
    OBSERVED,
    CANDIDATE,
    AGREED,
    VERIFIED_COMPLETED,
    VERIFIED_LOAN,
    VERIFIED_FREE_TRANSFER,
    CANCELLED,
    UNKNOWN,
    REVIEW_REQUIRED,
)

ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    OBSERVED: frozenset({CANDIDATE, REVIEW_REQUIRED, CANCELLED, UNKNOWN}),
    CANDIDATE: frozenset({AGREED, REVIEW_REQUIRED, CANCELLED, UNKNOWN}),
    AGREED: frozenset(
        {VERIFIED_COMPLETED, VERIFIED_LOAN, VERIFIED_FREE_TRANSFER, REVIEW_REQUIRED, CANCELLED, UNKNOWN}
    ),
    VERIFIED_COMPLETED: frozenset(),
    VERIFIED_LOAN: frozenset(),
    VERIFIED_FREE_TRANSFER: frozenset(),
    CANCELLED: frozenset(),
    UNKNOWN: frozenset({CANDIDATE, REVIEW_REQUIRED, CANCELLED}),
    REVIEW_REQUIRED: frozenset({CANDIDATE, CANCELLED, UNKNOWN}),
}

LEARNING_ELIGIBLE = frozenset({VERIFIED_COMPLETED, VERIFIED_LOAN, VERIFIED_FREE_TRANSFER})


class InvalidTransition(ValueError):
    """非法状态转换。"""


def can_transition(current: str, target: str) -> bool:
    if current == target:
        return True
    return target in ALLOWED_TRANSITIONS.get(current, frozenset())


def validate_transition(current: str, target: str) -> None:
    if current not in STATES or target not in STATES:
        raise InvalidTransition(f"未知状态：{current} → {target}")
    if not can_transition(current, target):
        raise InvalidTransition(f"不允许的交易状态转换：{current} → {target}")


def record_transition(
    session: Session,
    save_id: int,
    *,
    player_instance_id: int | None,
    player_identity: str | None,
    event_type: str,
    current_state: str,
    target_state: str,
    transaction_type: str | None = None,
    amount: float | None = None,
    currency: str | None = None,
    game_date: date | None = None,
    source: str = "observation",
    evidence: dict[str, Any] | None = None,
    confidence: float | None = None,
) -> TransferLearningEvent:
    """校验并记录一次状态转换；同一事件重复调用不会重复写。"""
    validate_transition(current_state, target_state)
    payload = {
        "player_instance_id": player_instance_id,
        "event_type": event_type,
        "from": current_state,
        "to": target_state,
        "game_date": game_date.isoformat() if game_date else None,
        "amount": amount,
        "currency": currency,
        "source": source,
    }
    key = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()[:48]
    existing = session.scalar(
        select(TransferLearningEvent).where(
            TransferLearningEvent.fm_save_id == save_id,
            TransferLearningEvent.event_key == key,
        )
    )
    if existing is not None:
        return existing
    event = TransferLearningEvent(
        fm_save_id=save_id,
        event_key=key,
        event_type=event_type,
        transaction_type=transaction_type,
        verification_status=target_state,
        player_instance_id=player_instance_id,
        player_identity=player_identity,
        amount=amount,
        currency=currency,
        game_date=game_date,
        source=source,
        learning_eligible=target_state in LEARNING_ELIGIBLE,
        evidence_json=json.dumps(
            {"previous_state": current_state, "confidence": confidence, **(evidence or {})},
            ensure_ascii=False,
            sort_keys=True,
        ),
    )
    session.add(event)
    session.flush()
    return event
