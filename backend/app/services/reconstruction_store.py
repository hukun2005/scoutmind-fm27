"""身份绑定与转会还原的持久化（V4.5.1）。

写入规则：

* 身份绑定只追加，不覆盖历史；``logical_key`` 是跨时间隔离依据；
* 证据记录按内容指纹幂等写入，同一来源同一记录不会重复；
* 还原事件按 ``(fm_save_id, dedupe_key)`` 幂等写入，重复运行不增加交易数量；
* 已写入的原始证据不会被后续解析结果覆盖。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    FmSave,
    ReconstructedTransferEvent,
    SaveBindingRecord,
    TransferEvidenceRecord,
)
from .save_identity_binding import SaveBindingResult, resolve_save_scope
from .transfer_reconstruction import (
    ReconstructionResult,
    TransferEvidence,
    _group_key,
)

SERVICE_VERSION = "reconstruction-store/v1"


def _utc_naive(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc).replace(tzinfo=None)
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def _path_hash(path: str | None) -> str | None:
    if not path:
        return None
    return hashlib.sha256(path.encode("utf-8")).hexdigest()


def _evidence_fingerprint(record: TransferEvidence) -> str:
    payload = "|".join(
        [
            record.source,
            record.player_uid or "",
            record.player_name or "",
            record.from_club_uid or record.from_club_name or "",
            record.to_club_uid or record.to_club_name or "",
            record.event_date.isoformat() if record.event_date else "",
            record.transfer_kind or "",
            record.reference or "",
            str(record.fee_amount) if record.fee_amount is not None else "",
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:48]


def record_binding(
    db: Session,
    binding: SaveBindingResult,
    *,
    fm_save_id: int | None = None,
) -> SaveBindingRecord:
    """追加一条身份绑定结论（不做去重，保留判定历史）。"""
    selected = binding.selected
    scope = resolve_save_scope(binding)
    row = SaveBindingRecord(
        fm_save_id=fm_save_id,
        status=binding.status,
        confidence=binding.confidence,
        logical_key=scope["logical_key"],
        file_key=scope["file_key"],
        runtime_key=scope["runtime_key"],
        career_key=scope["career_key"],
        source_path_hash=_path_hash(str(selected.candidate.path) if selected else None),
        source_file_name=selected.candidate.path.name if selected else None,
        file_sha256=(
            selected.save_identity.file.sha256 if selected else None
        ),
        game_build=selected.save_identity.build if selected else binding.runtime.game_build,
        game_date=selected.save_identity.game_date if selected else binding.runtime.game_date,
        manager_name=binding.runtime.manager_name,
        club_name=binding.runtime.club_name,
        evidence_json=json.dumps(binding.to_dict(), ensure_ascii=False, default=str),
        reasons_json=json.dumps(list(binding.reasons), ensure_ascii=False),
        observed_at=_utc_naive(binding.matched_at),
    )
    db.add(row)
    db.flush()
    return row


def latest_binding(db: Session, fm_save_id: int | None = None) -> SaveBindingRecord | None:
    statement = select(SaveBindingRecord)
    if fm_save_id is not None:
        statement = statement.where(SaveBindingRecord.fm_save_id == fm_save_id)
    return db.scalar(statement.order_by(SaveBindingRecord.observed_at.desc(), SaveBindingRecord.id.desc()).limit(1))


def record_evidence(
    db: Session,
    *,
    save: FmSave,
    records: Iterable[TransferEvidence],
    group_keys: dict[int, str] | None = None,
) -> dict[str, int]:
    """幂等写入证据；同一内容指纹只写一次。"""
    records = list(records)
    fingerprints = [_evidence_fingerprint(record) for record in records]
    existing: set[str] = set()
    for start in range(0, len(fingerprints), 400):
        chunk = fingerprints[start : start + 400]
        existing.update(
            db.scalars(
                select(TransferEvidenceRecord.reference).where(
                    TransferEvidenceRecord.fm_save_id == save.id,
                    TransferEvidenceRecord.reference.in_(chunk),
                )
            ).all()
        )

    inserted = 0
    for record, fingerprint in zip(records, fingerprints):
        if fingerprint in existing:
            continue
        existing.add(fingerprint)
        db.add(
            TransferEvidenceRecord(
                fm_save_id=save.id,
                transfer_group_key=_group_key(record),
                source=record.source,
                player_uid=record.player_uid,
                player_name=record.player_name,
                from_club_uid=record.from_club_uid,
                from_club_name=record.from_club_name,
                to_club_uid=record.to_club_uid,
                to_club_name=record.to_club_name,
                event_date=record.event_date,
                fee_amount=record.fee_amount,
                fee_currency=record.fee_currency,
                transfer_kind=record.transfer_kind,
                # reference 列同时承担“证据内容指纹”的幂等键；原始引用保留在 payload。
                reference=fingerprint,
                observed_at=_utc_naive(record.observed_at),
                payload_json=json.dumps(record.to_dict(), ensure_ascii=False, default=str),
            )
        )
        inserted += 1
    db.flush()
    return {"inserted": inserted, "skipped": len(records) - inserted, "total": len(records)}


def persist_reconstruction(
    db: Session,
    *,
    save: FmSave,
    result: ReconstructionResult,
) -> dict[str, Any]:
    """一次性写入证据与还原事件；调用方负责提交事务。"""
    evidence: list[TransferEvidence] = []
    for event in result.events:
        evidence.extend(event.evidence)
    evidence_stats = record_evidence(db, save=save, records=evidence)

    keys = [event.dedupe_key for event in result.events]
    existing: set[str] = set()
    for start in range(0, len(keys), 400):
        chunk = keys[start : start + 400]
        existing.update(
            db.scalars(
                select(ReconstructedTransferEvent.dedupe_key).where(
                    ReconstructedTransferEvent.fm_save_id == save.id,
                    ReconstructedTransferEvent.dedupe_key.in_(chunk),
                )
            ).all()
        )

    inserted = 0
    skipped = 0
    for event, key in zip(result.events, keys):
        if key in existing:
            skipped += 1
            continue
        existing.add(key)
        db.add(
            ReconstructedTransferEvent(
                fm_save_id=save.id,
                transfer_group_key=event.transfer_group_key,
                dedupe_key=key,
                event_type=event.event_type,
                player_uid=event.player_uid,
                player_name=event.player_name,
                from_club_uid=event.from_club_uid,
                from_club_name=event.from_club_name,
                to_club_uid=event.to_club_uid,
                to_club_name=event.to_club_name,
                event_date=event.event_date,
                fee_amount=event.fee_amount,
                fee_currency=event.fee_currency,
                verification_status=event.verification_status,
                confidence=event.confidence,
                evidence_json=json.dumps(
                    [item.to_dict() for item in event.evidence], ensure_ascii=False, default=str
                ),
                reasons_json=json.dumps(list(event.reasons), ensure_ascii=False),
                contract_event_keys_json=json.dumps(
                    list(event.linked_contract_event_keys), ensure_ascii=False
                ),
            )
        )
        inserted += 1
    db.flush()
    return {
        "evidence": evidence_stats,
        "events": {"inserted": inserted, "skipped": skipped, "total": len(result.events)},
        "counts": result.counts,
    }


__all__ = [
    "latest_binding",
    "persist_reconstruction",
    "record_binding",
    "record_evidence",
]
