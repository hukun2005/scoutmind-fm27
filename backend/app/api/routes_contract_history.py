"""合同事件与存档快照查询 API（V4.5.0）。

只读接口：合同事件由本地已验证快照派生并写入，**不接受**通过 HTTP 直接伪造事件。
任何金额缺失都返回 ``null``，不会用 0 或猜测值替代。
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import ContractEvent, FmSave, SaveSnapshot
from .deps import get_active_save

router = APIRouter()

VERIFICATION_STATUSES = {"VERIFIED", "PARTIALLY_VERIFIED", "NOT_VERIFIED"}


def _event_payload(row: ContractEvent) -> dict[str, Any]:
    return {
        "id": row.id,
        "player_uid": row.player_uid,
        "player_name": row.player_name,
        "event_type": row.event_type,
        "event_category": row.event_category,
        "from_club_uid": row.from_club_uid,
        "from_club_name": row.from_club_name,
        "to_club_uid": row.to_club_uid,
        "to_club_name": row.to_club_name,
        "event_date": row.event_date.isoformat() if row.event_date else None,
        "contract_start": row.contract_start.isoformat() if row.contract_start else None,
        "contract_end": row.contract_end.isoformat() if row.contract_end else None,
        "contract_kind": row.contract_kind,
        "wage": row.wage,
        "currency": row.currency,
        "clauses": json.loads(row.clauses_json or "[]"),
        "fee_amount": row.fee_amount,
        "fee_currency": row.fee_currency,
        "evidence_source": row.evidence_source,
        "derivation_rule": row.derivation_rule,
        "verification_status": row.verification_status,
        "chain_index": row.chain_index,
        "save_snapshot_id": row.save_snapshot_id,
    }


@router.get("/contract-history/events", summary="查询合同链派生事件")
def list_contract_events(
    save: FmSave = Depends(get_active_save),
    db: Session = Depends(get_db),
    player_uid: str | None = Query(default=None),
    event_type: str | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    statement = select(ContractEvent).where(ContractEvent.fm_save_id == save.id)
    if player_uid:
        statement = statement.where(ContractEvent.player_uid == player_uid)
    if event_type:
        statement = statement.where(ContractEvent.event_type == event_type)
    if verification_status:
        if verification_status not in VERIFICATION_STATUSES:
            verification_status = "NOT_VERIFIED"
        statement = statement.where(ContractEvent.verification_status == verification_status)
    statement = statement.order_by(ContractEvent.id.desc()).limit(limit)
    rows = db.scalars(statement).all()
    total = db.scalar(
        select(func.count(ContractEvent.id)).where(ContractEvent.fm_save_id == save.id)
    )
    return {
        "save_id": save.id,
        "total": int(total or 0),
        "returned": len(rows),
        "items": [_event_payload(row) for row in rows],
        "note": "合同链事件不代表转会完成；fee_amount 为 null 表示未知，而不是 0。",
    }


@router.get("/contract-history/summary", summary="合同事件统计")
def contract_event_summary(
    save: FmSave = Depends(get_active_save),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    by_type = db.execute(
        select(ContractEvent.event_type, func.count(ContractEvent.id))
        .where(ContractEvent.fm_save_id == save.id)
        .group_by(ContractEvent.event_type)
    ).all()
    by_verification = db.execute(
        select(ContractEvent.verification_status, func.count(ContractEvent.id))
        .where(ContractEvent.fm_save_id == save.id)
        .group_by(ContractEvent.verification_status)
    ).all()
    by_category = db.execute(
        select(ContractEvent.event_category, func.count(ContractEvent.id))
        .where(ContractEvent.fm_save_id == save.id)
        .group_by(ContractEvent.event_category)
    ).all()
    total = db.scalar(
        select(func.count(ContractEvent.id)).where(ContractEvent.fm_save_id == save.id)
    )
    known_fee = db.scalar(
        select(func.count(ContractEvent.id)).where(
            ContractEvent.fm_save_id == save.id,
            ContractEvent.fee_amount.is_not(None),
        )
    )
    return {
        "save_id": save.id,
        "total": int(total or 0),
        "by_type": {name: int(count) for name, count in by_type},
        "by_verification": {name: int(count) for name, count in by_verification},
        "by_category": {name: int(count) for name, count in by_category},
        "events_with_known_fee": int(known_fee or 0),
        "transfer_events_from_contract_chain": int(
            sum(
                count
                for name, count in by_type
                if name in {"TRANSFER_AGREED", "TRANSFER_COMPLETED"}
            )
        ),
    }


@router.get("/contract-history/snapshots", summary="查询已验证的存档快照")
def list_snapshots(
    save: FmSave = Depends(get_active_save),
    db: Session = Depends(get_db),
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    rows = db.scalars(
        select(SaveSnapshot)
        .where(SaveSnapshot.fm_save_id == save.id)
        .order_by(SaveSnapshot.taken_at.desc())
        .limit(limit)
    ).all()
    return {
        "save_id": save.id,
        "items": [
            {
                "id": row.id,
                "sha256": row.sha256,
                "source_file_name": row.source_file_name,
                "source_size_bytes": row.source_size_bytes,
                "source_modified_at": row.source_modified_at.isoformat()
                if row.source_modified_at
                else None,
                "game_build": row.game_build,
                "game_date": row.game_date.isoformat() if row.game_date else None,
                "consistency_status": row.consistency_status,
                "reason": row.reason,
                "taken_at": row.taken_at.isoformat(),
            }
            for row in rows
        ],
    }
