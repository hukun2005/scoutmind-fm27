"""合同事件/存档快照的持久化（V4.5.0）。

写入规则：

* 只接受一致性校验通过的快照元数据（``status='verified'``）；
* ``contract_events`` 按 ``(fm_save_id, dedupe_key)`` 幂等写入，重复读取不产生重复事件；
* 合同链路线禁止写入转会类事件与任何金额（``fee_amount`` 必须为 NULL）；
* 所有验证状态、推导规则与原始记录逐条保存，便于人工复核。

本模块不读取存档、不复制文件，只负责把已验证的结果写入业务库。
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import ContractEvent, FmSave, SaveSnapshot
from .contract_events import (
    ContractChainInput,
    ContractEventDraft,
    ContractEventType,
    derive_contract_events,
    event_type_counts,
    summarize_chains,
)
from .save_snapshot import SaveSnapshotResult

#: 合同链路线绝不允许写入的事件类型。
FORBIDDEN_CHAIN_EVENTS = {
    ContractEventType.TRANSFER_AGREED.value,
    ContractEventType.TRANSFER_COMPLETED.value,
}


def source_path_hash(path: str) -> str:
    return hashlib.sha256(path.encode("utf-8")).hexdigest()


def _dedupe_key(event: ContractEventDraft) -> str:
    return hashlib.sha256(event.dedupe_basis.encode("utf-8")).hexdigest()[:40]


def record_snapshot(
    db: Session,
    *,
    save: FmSave,
    snapshot: SaveSnapshotResult,
    game_build: str | None = None,
    game_date: date | None = None,
) -> SaveSnapshot:
    """持久化一次已验证快照；同一存档同一哈希只记录一次。"""
    if not snapshot.verified or not snapshot.sha256 or not snapshot.snapshot_path:
        raise ValueError("只能记录通过一致性校验的快照")
    existing = db.scalar(
        select(SaveSnapshot).where(
            SaveSnapshot.fm_save_id == save.id,
            SaveSnapshot.sha256 == snapshot.sha256,
        )
    )
    if existing is not None:
        return existing
    row = SaveSnapshot(
        fm_save_id=save.id,
        source_path_hash=source_path_hash(snapshot.source_path),
        source_file_name=snapshot.source_path.replace("\\", "/").rsplit("/", 1)[-1],
        source_size_bytes=snapshot.size_bytes,
        source_modified_at=snapshot.source_modified_at.replace(tzinfo=None)
        if snapshot.source_modified_at
        else None,
        sha256=snapshot.sha256,
        consistency_status=snapshot.status,
        reason=snapshot.reason or "manual",
        game_build=game_build,
        game_date=game_date,
        manifest_json=json.dumps(snapshot.to_dict(), ensure_ascii=False, default=str),
        taken_at=snapshot.disk_observed_at.replace(tzinfo=None),
    )
    db.add(row)
    db.flush()
    return row


def ingest_events(
    db: Session,
    *,
    save: FmSave,
    snapshot_row: SaveSnapshot | None,
    events: Iterable[ContractEventDraft],
) -> dict[str, Any]:
    """幂等写入合同事件；返回写入/跳过计数。"""
    events = list(events)
    for event in events:
        if event.event_type.value in FORBIDDEN_CHAIN_EVENTS:
            raise ValueError(
                f"合同链路线不得写入转会事件：{event.event_type.value}；转会必须来自独立证据源"
            )
        if event.fee_amount is not None:
            raise ValueError("合同链不提供转会费，fee_amount 必须为 NULL")

    keys = [_dedupe_key(event) for event in events]
    existing: set[str] = set()
    # SQLite 的绑定参数有上限；真实存档一次可能有 8 万条事件，必须分块查询。
    for start in range(0, len(keys), 400):
        chunk = keys[start : start + 400]
        existing.update(
            db.scalars(
                select(ContractEvent.dedupe_key).where(
                    ContractEvent.fm_save_id == save.id,
                    ContractEvent.dedupe_key.in_(chunk),
                )
            ).all()
        )

    inserted = 0
    skipped = 0
    for event, key in zip(events, keys):
        if key in existing:
            skipped += 1
            continue
        existing.add(key)
        db.add(
            ContractEvent(
                fm_save_id=save.id,
                save_snapshot_id=snapshot_row.id if snapshot_row else None,
                player_uid=str(event.player_uid) if event.player_uid is not None else None,
                player_name=event.player_name,
                event_type=event.event_type.value,
                event_category=event.category,
                from_club_uid=str(event.from_club_uid) if event.from_club_uid is not None else None,
                from_club_name=event.from_club_name,
                to_club_uid=str(event.to_club_uid) if event.to_club_uid is not None else None,
                to_club_name=event.to_club_name,
                event_date=event.event_date,
                contract_start=event.contract_start,
                contract_end=event.contract_end,
                contract_kind=event.contract_kind,
                wage=event.wage,
                currency=None,
                clauses_json=json.dumps(list(event.clauses), ensure_ascii=False),
                fee_amount=None,
                fee_currency=None,
                evidence_source=event.evidence_source,
                derivation_rule=event.derivation_rule,
                verification_status=event.verification_status,
                chain_index=event.chain_index,
                raw_record_json=json.dumps(event.raw_record, ensure_ascii=False, default=str),
                reasons_json=json.dumps(list(event.reasons), ensure_ascii=False),
                dedupe_key=key,
            )
        )
        inserted += 1
    db.flush()
    return {"inserted": inserted, "skipped": skipped, "total": len(events)}


def persist_contract_chains(
    db: Session,
    *,
    save: FmSave,
    snapshot: SaveSnapshotResult,
    items: Iterable[ContractChainInput],
    game_date: date | None,
    known_player_uids: Iterable[int] | None = None,
    known_club_uids: Iterable[int] | None = None,
    game_build: str | None = None,
) -> dict[str, Any]:
    """一次性完成：记录快照 → 派生事件 → 幂等写入。

    返回统计，调用方负责 ``db.commit()``；异常时调用方回滚。
    """
    items = list(items)
    snapshot_row = record_snapshot(
        db, save=save, snapshot=snapshot, game_build=game_build, game_date=game_date
    )
    all_events: list[ContractEventDraft] = []
    for item in items:
        all_events.extend(
            derive_contract_events(
                item,
                game_date=game_date,
                known_player_uids=known_player_uids,
                known_club_uids=known_club_uids,
            )
        )
    write_stats = ingest_events(
        db, save=save, snapshot_row=snapshot_row, events=all_events
    )
    return {
        "snapshot_id": snapshot_row.id,
        "snapshot_sha256": snapshot_row.sha256,
        "chain_summary": summarize_chains(items, game_date=game_date),
        "event_counts": event_type_counts(all_events),
        "write": write_stats,
    }


__all__ = [
    "FORBIDDEN_CHAIN_EVENTS",
    "ingest_events",
    "persist_contract_chains",
    "record_snapshot",
    "source_path_hash",
]
