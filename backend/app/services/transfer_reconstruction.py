"""历史转会事件还原（V4.5.1）。

**合同链是合同事实，不是转会账本。** 本模块只在存在独立交易证据时生成转会事件：

1. 合同续约 → 不生成转会；
2. 合同终止 → 不生成“出售”；
3. 俱乐部变化 → 只证明注册/合同关系变化，不证明成交；
4. 预签约 → 不视为已完成转会；
5. 租借 → 只生成租借事件，不生成永久转会；
6. 自由转会 / 解约 → 必须有明确来源；
7. 合同开始日期 ≠ 成交日期；
8. 工资 ≠ 转会费；
9. 金额未知 → ``None``（NULL），绝不用 0 或猜测值；
10. 没有交易证据 → 不生成 ``VERIFIED`` 转会。

同一笔转会可能对应多条合同记录或多次抓取：按“球员 + 原俱乐部 + 新俱乐部 + 成交日期”
建立 ``transfer_group_key`` 去重，证据合并而不是覆盖。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any, Iterable, Mapping


class EvidenceSource(str, Enum):
    """任务书要求的证据来源。"""

    CONTRACT_CHAIN = "CONTRACT_CHAIN"
    FM27_TRANSFER_HISTORY = "FM27_TRANSFER_HISTORY"
    FMSUPERSCOUT_RUNTIME = "FMSUPERSCOUT_RUNTIME"
    SAVE_METADATA = "SAVE_METADATA"
    OFFICIAL_EXTERNAL_SOURCE = "OFFICIAL_EXTERNAL_SOURCE"
    OCR_SCREENSHOT = "OCR_SCREENSHOT"
    MANUAL_IMPORT = "MANUAL_IMPORT"


#: 可以独立证明“发生了一笔转会”的来源（仍受日期/俱乐部一致性约束）。
AUTHORITATIVE_SOURCES = frozenset(
    {EvidenceSource.FM27_TRANSFER_HISTORY.value, EvidenceSource.OFFICIAL_EXTERNAL_SOURCE.value}
)
#: 只能作为辅助/候选的来源。
AUXILIARY_SOURCES = frozenset(
    {
        EvidenceSource.FMSUPERSCOUT_RUNTIME.value,
        EvidenceSource.OCR_SCREENSHOT.value,
        EvidenceSource.MANUAL_IMPORT.value,
        EvidenceSource.SAVE_METADATA.value,
        EvidenceSource.CONTRACT_CHAIN.value,
    }
)

VERIFIED = "VERIFIED"
PARTIALLY_VERIFIED = "PARTIALLY_VERIFIED"
NOT_VERIFIED = "NOT_VERIFIED"
UNKNOWN = "UNKNOWN"

#: 转会事件类别。
TRANSFER_EVENT_TYPES = frozenset(
    {
        "TRANSFER_AGREED",
        "TRANSFER_COMPLETED",
        "FREE_TRANSFER",
        "RELEASED",
        "LOAN_STARTED",
        "LOAN_ENDED",
        "LOAN_EXTENDED",
    }
)
#: 只有这些事件计入“历史转会数量”。
PERMANENT_TRANSFER_TYPES = frozenset(
    {"TRANSFER_COMPLETED", "FREE_TRANSFER", "RELEASED", "TRANSFER_AGREED"}
)

TRANSFER_KIND_MAP = {
    "PERMANENT": "TRANSFER_COMPLETED",
    "TRANSFER": "TRANSFER_COMPLETED",
    "SIGNING": "TRANSFER_COMPLETED",
    "AGREED": "TRANSFER_AGREED",
    "FREE": "FREE_TRANSFER",
    "FREE_TRANSFER": "FREE_TRANSFER",
    "BOSMAN": "FREE_TRANSFER",
    "RELEASE": "RELEASED",
    "RELEASED": "RELEASED",
    "LOAN": "LOAN_STARTED",
    "LOAN_START": "LOAN_STARTED",
    "LOAN_END": "LOAN_ENDED",
    "LOAN_EXTENSION": "LOAN_EXTENDED",
}


def _norm(value: str | None) -> str:
    return (value or "").strip().lower()


def _identity(*parts: Any) -> str:
    return "|".join("" if part is None else str(part) for part in parts)


@dataclass(frozen=True)
class TransferEvidence:
    """一条独立证据记录。不同来源永不相互覆盖。"""

    source: str
    player_uid: str | None = None
    player_name: str | None = None
    from_club_uid: str | None = None
    from_club_name: str | None = None
    to_club_uid: str | None = None
    to_club_name: str | None = None
    event_date: date | None = None
    fee_amount: float | None = None
    fee_currency: str | None = None
    transfer_kind: str | None = None
    #: 来源自身的记录 ID / 页面位置，便于回溯。
    reference: str | None = None
    observed_at: datetime | None = None
    raw: Mapping[str, Any] = field(default_factory=dict)

    @property
    def is_authoritative(self) -> bool:
        return self.source in AUTHORITATIVE_SOURCES

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "player_uid": self.player_uid,
            "player_name": self.player_name,
            "from_club_uid": self.from_club_uid,
            "from_club_name": self.from_club_name,
            "to_club_uid": self.to_club_uid,
            "to_club_name": self.to_club_name,
            "event_date": self.event_date.isoformat() if self.event_date else None,
            "fee_amount": self.fee_amount,
            "fee_currency": self.fee_currency,
            "transfer_kind": self.transfer_kind,
            "reference": self.reference,
            "observed_at": self.observed_at.isoformat() if self.observed_at else None,
            "raw": dict(self.raw),
        }


@dataclass(frozen=True)
class ReconstructedEvent:
    """还原后的转会/租借/解约事件。"""

    event_type: str
    player_uid: str | None
    player_name: str | None
    from_club_uid: str | None
    from_club_name: str | None
    to_club_uid: str | None
    to_club_name: str | None
    event_date: date | None
    fee_amount: float | None
    fee_currency: str | None
    transfer_group_key: str
    evidence: tuple[TransferEvidence, ...]
    verification_status: str
    confidence: str
    reasons: tuple[str, ...] = ()
    linked_contract_event_keys: tuple[str, ...] = ()

    @property
    def is_permanent_transfer(self) -> bool:
        return self.event_type in PERMANENT_TRANSFER_TYPES

    @property
    def dedupe_key(self) -> str:
        return _identity(
            self.player_uid or _norm(self.player_name),
            self.event_type,
            self.from_club_uid or _norm(self.from_club_name),
            self.to_club_uid or _norm(self.to_club_name),
            self.event_date.isoformat() if self.event_date else "",
            self.transfer_group_key,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_type": self.event_type,
            "player_uid": self.player_uid,
            "player_name": self.player_name,
            "from_club_uid": self.from_club_uid,
            "from_club_name": self.from_club_name,
            "to_club_uid": self.to_club_uid,
            "to_club_name": self.to_club_name,
            "event_date": self.event_date.isoformat() if self.event_date else None,
            "fee_amount": self.fee_amount,
            "fee_currency": self.fee_currency,
            "transfer_group_key": self.transfer_group_key,
            "verification_status": self.verification_status,
            "confidence": self.confidence,
            "reasons": list(self.reasons),
            "evidence": [item.to_dict() for item in self.evidence],
        }


@dataclass(frozen=True)
class ReconstructionResult:
    events: tuple[ReconstructedEvent, ...]
    matched_contract_events: int
    unmatched_club_changes: int
    conflicts: tuple[dict[str, Any], ...]
    notes: tuple[str, ...]

    @property
    def counts(self) -> dict[str, Any]:
        by_type = Counter(event.event_type for event in self.events)
        by_status = Counter(event.verification_status for event in self.events)
        permanent = [event for event in self.events if event.is_permanent_transfer]
        return {
            "events_total": len(self.events),
            "by_type": dict(sorted(by_type.items())),
            "by_status": dict(sorted(by_status.items())),
            "permanent_transfers": len(permanent),
            "verified_permanent_transfers": sum(
                1 for event in permanent if event.verification_status == VERIFIED
            ),
            "unverified_permanent_transfers": sum(
                1 for event in permanent if event.verification_status != VERIFIED
            ),
            "events_with_known_fee": sum(1 for event in self.events if event.fee_amount is not None),
            "matched_contract_events": self.matched_contract_events,
            "unmatched_club_changes": self.unmatched_club_changes,
            "conflicts": len(self.conflicts),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "events": [event.to_dict() for event in self.events],
            "counts": self.counts,
            "conflicts": list(self.conflicts),
            "notes": list(self.notes),
        }


def _event_type(evidence: TransferEvidence) -> str:
    kind = _norm(evidence.transfer_kind).upper()
    return TRANSFER_KIND_MAP.get(kind, "TRANSFER_COMPLETED")


def _group_key(evidence: TransferEvidence) -> str:
    """同一笔转会的聚合键。

    按“球员 + 事件类型 + 成交日期”聚合，**故意不包含俱乐部**：
    这样同一笔转会若被不同来源写成不同的原/新俱乐部，会进入同一组并被识别为冲突，
    而不是被拆成两笔转会重复计数。缺少日期时该组标记为“可能合并多笔交易”。
    """
    identity = evidence.player_uid or _norm(evidence.player_name)
    day = evidence.event_date.isoformat() if evidence.event_date else "unknown-date"
    return _identity(identity, _event_type(evidence), day)


def _fee_for(event_type: str, fee: float | None) -> float | None:
    """未知金额必须为 NULL；只有来源明确为自由转会/解约时才允许 0。"""
    if fee is not None:
        return float(fee)
    if event_type in {"FREE_TRANSFER", "RELEASED"}:
        return 0.0
    return None


def _clubs_conflict(records: list[TransferEvidence]) -> tuple[bool, str | None]:
    froms = {(record.from_club_uid or _norm(record.from_club_name)) for record in records if record.from_club_uid or record.from_club_name}
    tos = {(record.to_club_uid or _norm(record.to_club_name)) for record in records if record.to_club_uid or record.to_club_name}
    if len(froms) > 1:
        return True, "同一笔转会证据中出现多个原俱乐部"
    if len(tos) > 1:
        return True, "同一笔转会证据中出现多个新俱乐部"
    dates = {record.event_date for record in records if record.event_date is not None}
    if len(dates) > 1:
        return True, "同一笔转会证据中出现多个成交日期"
    return False, None


def _contract_support(
    contract_events: Iterable[Any],
    player_uid: str | None,
    from_club: str | None,
    to_club: str | None,
) -> tuple[bool, list[str]]:
    """检查合同链是否有可佐证的俱乐部变化（只作为辅助证据）。"""
    linked: list[str] = []
    for event in contract_events:
        event_player = getattr(event, "player_uid", None)
        if player_uid is not None and event_player is not None and str(event_player) != str(player_uid):
            continue
        event_type = getattr(getattr(event, "event_type", None), "value", getattr(event, "event_type", None))
        if event_type != "CLUB_CHANGED":
            continue
        event_from = getattr(event, "from_club_uid", None)
        event_to = getattr(event, "to_club_uid", None)
        if from_club and to_club and str(event_from) == str(from_club) and str(event_to) == str(to_club):
            linked.append(str(getattr(event, "dedupe_basis", event_type)))
    return bool(linked), linked


@dataclass
class HistoricalTransferReconstructionEngine:
    """把独立交易证据还原为事件，并与合同链交叉引用。

    ``contract_events`` 只用于：
    * 佐证俱乐部变化；
    * 统计“没有交易证据的俱乐部变化”数量；
    绝不单独生成转会。
    """

    expected_parser_version: str = "v451"

    def reconstruct(
        self,
        contract_events: Iterable[Any] = (),
        evidence: Iterable[TransferEvidence] = (),
        *,
        game_date: date | None = None,
    ) -> ReconstructionResult:
        contract_events = list(contract_events)
        evidence = list(evidence)
        notes: list[str] = [
            "合同链不是转会账本：未匹配到独立证据的俱乐部变化只作为候选，不计入转会数量。",
        ]
        conflicts: list[dict[str, Any]] = []

        groups: dict[str, list[TransferEvidence]] = defaultdict(list)
        for record in evidence:
            if not (record.player_uid or record.player_name):
                conflicts.append(
                    {
                        "reason": "证据缺少球员身份，无法归属",
                        "evidence": record.to_dict(),
                    }
                )
                continue
            groups[_group_key(record)].append(record)

        events: list[ReconstructedEvent] = []
        matched_contract = 0
        for group_key, records in sorted(groups.items()):
            event_type = _event_type(records[0])
            has_conflict, conflict_reason = _clubs_conflict(records)
            if has_conflict:
                conflicts.append(
                    {
                        "group_key": group_key,
                        "reason": conflict_reason,
                        "evidence": [record.to_dict() for record in records],
                    }
                )
                events.append(
                    self._unknown_event(group_key, records, conflict_reason or "证据相互矛盾")
                )
                continue

            player_uid = next((record.player_uid for record in records if record.player_uid), None)
            player_name = next((record.player_name for record in records if record.player_name), None)
            from_uid = next((record.from_club_uid for record in records if record.from_club_uid), None)
            from_name = next((record.from_club_name for record in records if record.from_club_name), None)
            to_uid = next((record.to_club_uid for record in records if record.to_club_uid), None)
            to_name = next((record.to_club_name for record in records if record.to_club_name), None)
            event_date = next((record.event_date for record in records if record.event_date), None)
            fee = next((record.fee_amount for record in records if record.fee_amount is not None), None)
            currency = next((record.fee_currency for record in records if record.fee_currency), None)

            reasons: list[str] = []
            sources = {record.source for record in records}
            authoritative = bool(sources & AUTHORITATIVE_SOURCES)

            supported, linked_keys = _contract_support(contract_events, player_uid, from_uid, to_uid)
            if supported:
                matched_contract += len(linked_keys)
                reasons.append("合同链存在对应的俱乐部变化，仅作为辅助佐证")
            else:
                reasons.append("合同链没有对应的俱乐部变化记录；不能反过来否定交易证据")

            if event_date is None:
                reasons.append("缺少成交日期：不能使用合同开始日期代替")
                if event_type in PERMANENT_TRANSFER_TYPES:
                    verification = PARTIALLY_VERIFIED
                    confidence = "medium"
                else:
                    verification = PARTIALLY_VERIFIED
                    confidence = "medium"
            elif authoritative and (fee is not None or event_type in {"FREE_TRANSFER", "RELEASED"}):
                verification = VERIFIED
                confidence = "high"
                reasons.append("独立交易来源给出了成交日期与交易类型；金额缺失时保持 NULL")
            elif authoritative:
                verification = PARTIALLY_VERIFIED
                confidence = "medium"
                reasons.append("独立来源可确认交易，但金额未知，按要求保持 NULL")
            else:
                verification = PARTIALLY_VERIFIED
                confidence = "low"
                reasons.append("证据来自运行时/OCR/手工导入，需与官方或游戏内交易页面交叉验证")

            if event_type == "LOAN_STARTED":
                reasons.append("租借不等于永久转会，不计入转会数量")
            if event_type == "TRANSFER_AGREED":
                reasons.append("仅达成协议，不等于已完成转会")
            if game_date is not None and event_date is not None and event_date > game_date:
                reasons.append("成交日期晚于游戏日期：属于未来事件，必须保留为未发生")
                verification = PARTIALLY_VERIFIED

            transfer_evidence = tuple(
                sorted(records, key=lambda record: (record.source, record.reference or ""))
            )
            if supported:
                transfer_evidence = transfer_evidence + (
                    TransferEvidence(
                        source=EvidenceSource.CONTRACT_CHAIN.value,
                        player_uid=player_uid,
                        player_name=player_name,
                        from_club_uid=from_uid,
                        from_club_name=from_name,
                        to_club_uid=to_uid,
                        to_club_name=to_name,
                        transfer_kind="CLUB_CHANGED",
                        reference=",".join(linked_keys),
                        raw={"corroboration_only": True},
                    ),
                )

            events.append(
                ReconstructedEvent(
                    event_type=event_type,
                    player_uid=player_uid,
                    player_name=player_name,
                    from_club_uid=from_uid,
                    from_club_name=from_name,
                    to_club_uid=to_uid,
                    to_club_name=to_name,
                    event_date=event_date,
                    fee_amount=_fee_for(event_type, fee),
                    fee_currency=currency,
                    transfer_group_key=group_key,
                    evidence=transfer_evidence,
                    verification_status=verification,
                    confidence=confidence,
                    reasons=tuple(reasons),
                    linked_contract_event_keys=tuple(linked_keys),
                )
            )

        # 合同链里的俱乐部变化如果没有独立证据，只统计为候选，不生成转会。
        club_changes = [
            event
            for event in contract_events
            if getattr(getattr(event, "event_type", None), "value", None) == "CLUB_CHANGED"
        ]
        linked_players = {
            (event.player_uid, event.from_club_uid, event.to_club_uid)
            for event in events
            if event.player_uid
        }
        unmatched = 0
        for event in club_changes:
            key = (
                str(getattr(event, "player_uid", "")) if getattr(event, "player_uid", None) else None,
                str(getattr(event, "from_club_uid", "")) if getattr(event, "from_club_uid", None) else None,
                str(getattr(event, "to_club_uid", "")) if getattr(event, "to_club_uid", None) else None,
            )
            if key not in linked_players:
                unmatched += 1

        # 证据级去重（同一来源同一 reference 只保留一次）。
        deduped: dict[str, ReconstructedEvent] = {}
        for event in events:
            deduped.setdefault(event.dedupe_key, event)

        return ReconstructionResult(
            events=tuple(deduped.values()),
            matched_contract_events=matched_contract,
            unmatched_club_changes=unmatched,
            conflicts=tuple(conflicts),
            notes=tuple(notes),
        )

    @staticmethod
    def _unknown_event(
        group_key: str, records: list[TransferEvidence], reason: str
    ) -> ReconstructedEvent:
        first = records[0]
        return ReconstructedEvent(
            event_type="UNKNOWN_EVENT",
            player_uid=first.player_uid,
            player_name=first.player_name,
            from_club_uid=first.from_club_uid,
            from_club_name=first.from_club_name,
            to_club_uid=first.to_club_uid,
            to_club_name=first.to_club_name,
            event_date=first.event_date,
            fee_amount=None,
            fee_currency=None,
            transfer_group_key=group_key,
            evidence=tuple(records),
            verification_status=NOT_VERIFIED,
            confidence="low",
            reasons=(reason, "证据相互矛盾，不做交易合并，也不生成已验证转会"),
        )


def summarize_reconstruction(result: ReconstructionResult) -> dict[str, Any]:
    return {
        "counts": result.counts,
        "notes": list(result.notes),
        "conflicts": len(result.conflicts),
    }


__all__ = [
    "AUTHORITATIVE_SOURCES",
    "AUXILIARY_SOURCES",
    "EvidenceSource",
    "HistoricalTransferReconstructionEngine",
    "NOT_VERIFIED",
    "PARTIALLY_VERIFIED",
    "PERMANENT_TRANSFER_TYPES",
    "ReconstructedEvent",
    "ReconstructionResult",
    "TRANSFER_EVENT_TYPES",
    "TransferEvidence",
    "UNKNOWN",
    "VERIFIED",
    "summarize_reconstruction",
]
