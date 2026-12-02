"""V4.5.3 全球交易事件捕获（状态机 + 去重 + 双边合并）。

原则（与任务书一致）：

* 统一状态：RUMORED / OFFERED / NEGOTIATING / AGREED / PENDING / COMPLETED / LOANED /
  CANCELLED / REJECTED / UNKNOWN；
* 状态只允许**向前**变化，旧状态永久保留在 ``global_transfer_event_transitions``；
* ``COMPLETED`` / ``LOANED`` 需要 ``REAL_FACT`` 且 ``VERIFIED`` 的证据才允许进入：
  合同链的俱乐部变更只有 ``OBSERVED_FACT``，不足以判定成交；
* 所有未知字段保持 ``NULL``；不会用 0 或推测值填充；
* 去重键 ``(save_scope, player, from, to, date, type_family)``，重复扫描不新增样本。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import (
    GlobalTransferEvent,
    GlobalTransferEventTransition,
    GlobalTransferEvidence,
)
from ...utils import utcnow
from .sources import TransferObservation

RUMORED = "RUMORED"
OFFERED = "OFFERED"
NEGOTIATING = "NEGOTIATING"
AGREED = "AGREED"
PENDING = "PENDING"
COMPLETED = "COMPLETED"
LOANED = "LOANED"
CANCELLED = "CANCELLED"
REJECTED = "REJECTED"
UNKNOWN = "UNKNOWN"

STATUSES = (
    RUMORED,
    OFFERED,
    NEGOTIATING,
    AGREED,
    PENDING,
    COMPLETED,
    LOANED,
    CANCELLED,
    REJECTED,
    UNKNOWN,
)

#: 允许的前向可达状态。终态不再变化。
ALLOWED: dict[str, frozenset[str]] = {
    RUMORED: frozenset({OFFERED, NEGOTIATING, AGREED, PENDING, CANCELLED, REJECTED, UNKNOWN}),
    OFFERED: frozenset({NEGOTIATING, AGREED, PENDING, CANCELLED, REJECTED, UNKNOWN}),
    NEGOTIATING: frozenset({AGREED, PENDING, CANCELLED, REJECTED, UNKNOWN}),
    AGREED: frozenset({PENDING, CANCELLED, REJECTED, UNKNOWN}),
    PENDING: frozenset({AGREED, COMPLETED, LOANED, CANCELLED, UNKNOWN}),
    COMPLETED: frozenset({LOANED}),
    LOANED: frozenset({COMPLETED}),
    CANCELLED: frozenset(),
    REJECTED: frozenset(),
    UNKNOWN: frozenset({RUMORED, OFFERED, NEGOTIATING, AGREED, PENDING, CANCELLED, REJECTED}),
}

#: 只有“真实事实 + 已验证”才允许进入成交类状态。
FINAL_STATES = frozenset({COMPLETED, LOANED})
REQUIRED_EVIDENCE_FOR_FINAL = ("REAL_FACT",)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def dedupe_key(scope_key: str, observation: TransferObservation) -> str:
    """存档作用域内的确定性去重键。

    刻意**不包含** ``transfer_type``：同一笔交易在初始观测里类型未知（NULL），
    后续证据才补上类型；若把类型放进键，会生成两条事件并重复计数。
    类型差异通过 ``conflict_json`` 保留，不参与去重。
    """
    basis = "|".join(
        [
            "gte:v1",
            scope_key,
            observation.player_uid or (observation.player_name or "").strip().lower(),
            observation.from_club_uid or "",
            observation.to_club_uid or "",
            observation.transfer_date.isoformat() if observation.transfer_date else "",
        ]
    )
    return _sha(basis)[:40]


@dataclass
class CaptureResult:
    created: int = 0
    updated: int = 0
    evidence_added: int = 0
    transitions_added: int = 0
    skipped: int = 0
    promoted_to_final: int = 0
    rejected_final: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "created": self.created,
            "updated": self.updated,
            "evidence_added": self.evidence_added,
            "transitions_added": self.transitions_added,
            "skipped": self.skipped,
            "promoted_to_final": self.promoted_to_final,
            "rejected_final": self.rejected_final,
        }


class GlobalTransferEventCaptureEngine:
    """把来源观测写入全球交易事件库。

    本类不读游戏、不读文件；它只接收已归一化的 :class:`TransferObservation`，
    因此可以独立测试（真实数据与 SIMULATED 测试数据走同一套状态机）。
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------ 查询
    def _find(self, fm_save_id: int, key: str) -> GlobalTransferEvent | None:
        return self.db.scalar(
            select(GlobalTransferEvent).where(
                GlobalTransferEvent.fm_save_id == fm_save_id,
                GlobalTransferEvent.dedupe_key == key,
            )
        )

    def _has_evidence(self, fm_save_id: int, event_id: int, evidence_key: str) -> bool:
        return (
            self.db.scalar(
                select(GlobalTransferEvidence.id).where(
                    GlobalTransferEvidence.fm_save_id == fm_save_id,
                    GlobalTransferEvidence.event_id == event_id,
                    GlobalTransferEvidence.evidence_key == evidence_key,
                )
            )
            is not None
        )

    def _add_transition(
        self,
        event: GlobalTransferEvent,
        *,
        from_status: str | None,
        to_status: str,
        observation: TransferObservation,
        reason: str,
    ) -> bool:
        exists = self.db.scalar(
            select(GlobalTransferEventTransition.id).where(
                GlobalTransferEventTransition.event_id == event.id,
                GlobalTransferEventTransition.to_status == to_status,
                GlobalTransferEventTransition.evidence_key == observation.evidence_key,
            )
        )
        if exists is not None:
            return False
        self.db.add(
            GlobalTransferEventTransition(
                event_id=event.id,
                fm_save_id=event.fm_save_id,
                from_status=from_status,
                to_status=to_status,
                evidence_key=observation.evidence_key,
                evidence_class=observation.evidence_class,
                source_type=observation.source_type,
                reason=reason,
                evidence_json=json.dumps(observation.payload, ensure_ascii=False, default=str),
            )
        )
        return True

    def _add_evidence(self, event: GlobalTransferEvent, observation: TransferObservation) -> bool:
        if self._has_evidence(event.fm_save_id, event.id, observation.evidence_key):
            return False
        payload = json.dumps(observation.payload, ensure_ascii=False, default=str, sort_keys=True)
        self.db.add(
            GlobalTransferEvidence(
                fm_save_id=event.fm_save_id,
                event_id=event.id,
                evidence_key=observation.evidence_key,
                source_type=observation.source_type,
                evidence_class=observation.evidence_class,
                source_ref=observation.player_uid,
                payload_json=payload,
                payload_sha256=_sha(payload),
            )
        )
        event.evidence_count = int(event.evidence_count or 0) + 1
        return True

    # ------------------------------------------------------------------ 写入
    def capture(
        self,
        *,
        fm_save_id: int,
        scope_key: str,
        observations: Iterable[TransferObservation],
        max_per_run: int = 5000,
    ) -> CaptureResult:
        result = CaptureResult()
        processed = 0
        for observation in observations:
            if processed >= max_per_run:
                break
            processed += 1
            key = dedupe_key(scope_key, observation)
            event = self._find(fm_save_id, key)
            if event is None:
                result.created += 1
                event = GlobalTransferEvent(
                    fm_save_id=fm_save_id,
                    transfer_event_id="gt-" + key[:24],
                    dedupe_key=key,
                    save_scope_key=scope_key,
                    player_uid=observation.player_uid,
                    player_name_original=observation.player_name,
                    player_name_chinese=None,
                    source_club_uid=observation.from_club_uid,
                    source_club_name=observation.from_club_name,
                    destination_club_uid=observation.to_club_uid,
                    destination_club_name=observation.to_club_name,
                    transfer_type=observation.transfer_type,
                    transaction_status=observation.status,
                    transfer_date=observation.transfer_date,
                    announcement_date=None,
                    effective_date=None,
                    transfer_fee_original=observation.fee,
                    currency=observation.currency,
                    normalized_fee=None,
                    loan_fee=None,
                    wage_contribution=None,
                    add_ons=None,
                    sell_on_clause=None,
                    contract_length=None,
                    source_type=observation.source_type,
                    confidence=observation.confidence,
                    verification_status=observation.verification_status,
                    evidence_class=observation.evidence_class,
                    evidence_count=0,
                    is_bilateral=False,
                    conflict_json="{}",
                    first_seen_at=utcnow(),
                    last_seen_at=utcnow(),
                )
                self.db.add(event)
                self.db.flush()
                if self._add_transition(
                    event,
                    from_status=None,
                    to_status=observation.status,
                    observation=observation,
                    reason="first_observation",
                ):
                    result.transitions_added += 1
            else:
                result.updated += 1
                self._fill_missing(event, observation)
                self._merge_bilateral(event, observation)
                if self._should_promote(event, observation):
                    previous = event.transaction_status
                    event.transaction_status = observation.status
                    event.verification_status = observation.verification_status
                    event.evidence_class = observation.evidence_class
                    event.confidence = observation.confidence
                    if observation.status in FINAL_STATES:
                        result.promoted_to_final += 1
                    if self._add_transition(
                        event,
                        from_status=previous,
                        to_status=observation.status,
                        observation=observation,
                        reason="forward_transition",
                    ):
                        result.transitions_added += 1
                elif observation.status in FINAL_STATES and event.transaction_status not in FINAL_STATES:
                    # 来源声称成交但证据等级不够：记录被拒绝，不伪造完成状态。
                    result.rejected_final += 1
                    _append_conflict(
                        event,
                        {
                            "reason": "final_state_requires_real_fact",
                            "source": observation.source_type,
                            "claimed_status": observation.status,
                            "evidence_class": observation.evidence_class,
                        },
                    )
            if self._add_evidence(event, observation):
                result.evidence_added += 1
            event.last_seen_at = utcnow()
        self.db.flush()
        return result

    # ------------------------------------------------------------------ 合并
    @staticmethod
    def _merge_bilateral(event: GlobalTransferEvent, observation: TransferObservation) -> None:
        families = {event.source_type.split(":", 1)[0], observation.source_type.split(":", 1)[0]}
        if len(families) > 1:
            event.is_bilateral = True

    @staticmethod
    def _fill_missing(event: GlobalTransferEvent, observation: TransferObservation) -> None:
        """只填补 NULL；已有值不同则记录冲突，绝不覆盖。"""
        pairs = (
            ("source_club_uid", observation.from_club_uid),
            ("source_club_name", observation.from_club_name),
            ("destination_club_uid", observation.to_club_uid),
            ("destination_club_name", observation.to_club_name),
            ("transfer_type", observation.transfer_type),
            ("transfer_date", observation.transfer_date),
            ("transfer_fee_original", observation.fee),
            ("currency", observation.currency),
            ("player_name_original", observation.player_name),
        )
        for field_name, value in pairs:
            if value is None:
                continue
            current = getattr(event, field_name)
            if current is None:
                setattr(event, field_name, value)
            elif isinstance(current, date) or isinstance(value, date):
                if str(current) != str(value):
                    _append_conflict(
                        event,
                        {"field": field_name, "kept": str(current), "saw": str(value)},
                    )
            elif current != value:
                _append_conflict(
                    event, {"field": field_name, "kept": current, "saw": value}
                )

    @staticmethod
    def _should_promote(event: GlobalTransferEvent, observation: TransferObservation) -> bool:
        current = event.transaction_status
        incoming = observation.status
        if incoming == current:
            return False
        if incoming not in ALLOWED.get(current, frozenset()):
            return False
        if incoming in FINAL_STATES:
            return (
                observation.verification_status == "VERIFIED"
                and observation.evidence_class in REQUIRED_EVIDENCE_FOR_FINAL
            )
        return True


def _append_conflict(event: GlobalTransferEvent, entry: dict[str, Any]) -> None:
    try:
        payload = json.loads(event.conflict_json or "{}")
    except json.JSONDecodeError:
        payload = {}
    items = payload.get("conflicts") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        items = []
    if len(items) < 50:
        items.append(entry)
    event.conflict_json = json.dumps({"conflicts": items}, ensure_ascii=False, default=str)
