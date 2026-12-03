"""V4.5.3 后台同步状态与全球交易事件 API。

只读查询为主；启停接口只改变后台线程与启用位，不操作游戏、不写存档。
所有计数都来自数据库真实统计，不把候选交易显示成已验证交易。
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import GlobalTransferEvent, GlobalTransferEventTransition, GlobalTransferEvidence
from ..services.passive_transfer import SOURCE_CAPABILITIES, get_background_sync_runtime

router = APIRouter()


def _runtime():
    return get_background_sync_runtime()


@router.get("/background-sync/status")
def background_sync_status(
    save_id: int | None = Query(default=None, description="按存档过滤状态；缺省使用当前存档"),
) -> dict[str, Any]:
    return _runtime().status(save_id=save_id)


@router.post("/background-sync/start")
def background_sync_start() -> dict[str, Any]:
    return _runtime().start()


@router.post("/background-sync/pause")
def background_sync_pause(reason: str = Query(default="user_paused")) -> dict[str, Any]:
    return _runtime().pause(reason)


@router.post("/background-sync/resume")
def background_sync_resume() -> dict[str, Any]:
    return _runtime().resume()


@router.post("/background-sync/tick")
def background_sync_tick() -> dict[str, Any]:
    """手动触发一次同步（验收与排障用；正常运行时由后台线程自动调用）。"""
    return _runtime().tick_once()


@router.get("/background-sync/capabilities")
def background_sync_capabilities() -> dict[str, Any]:
    return {
        "status_levels": ["VERIFIED", "PARTIALLY_VERIFIED", "UNVERIFIED", "UNSUPPORTED", "BLOCKED"],
        "sources": SOURCE_CAPABILITIES,
        "note": (
            "能力分级来自真实存档实测。FM27 存档/内存不提供全球已完成转会记录，"
            "因此 global_transfer_history 标记为 BLOCKED，而不是 READY。"
        ),
    }


@router.get("/background-sync/events")
def background_sync_events(
    db: Session = Depends(get_db),
    save_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
) -> dict[str, Any]:
    stmt = select(GlobalTransferEvent).order_by(GlobalTransferEvent.last_seen_at.desc())
    if save_id is not None:
        stmt = stmt.where(GlobalTransferEvent.fm_save_id == save_id)
    if status:
        stmt = stmt.where(GlobalTransferEvent.transaction_status == status.upper())
    rows = list(db.scalars(stmt.limit(limit)))
    return {
        "items": [
            {
                "id": row.id,
                "transfer_event_id": row.transfer_event_id,
                "player_uid": row.player_uid,
                "player_name": row.player_name_original or row.player_name_chinese,
                "from_club": row.source_club_name or row.source_club_uid,
                "to_club": row.destination_club_name or row.destination_club_uid,
                "status": row.transaction_status,
                "transfer_type": row.transfer_type,
                "transfer_date": row.transfer_date.isoformat() if row.transfer_date else None,
                "fee": row.transfer_fee_original,
                "currency": row.currency,
                "source_type": row.source_type,
                "verification_status": row.verification_status,
                "evidence_class": row.evidence_class,
                "evidence_count": row.evidence_count,
                "is_bilateral": row.is_bilateral,
                "first_seen_at": row.first_seen_at.isoformat() if row.first_seen_at else None,
                "last_seen_at": row.last_seen_at.isoformat() if row.last_seen_at else None,
            }
            for row in rows
        ],
        "count": len(rows),
    }


@router.get("/background-sync/events/{event_id}")
def background_sync_event_detail(event_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    row = db.get(GlobalTransferEvent, event_id)
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "event_not_found"})
    transitions = list(
        db.scalars(
            select(GlobalTransferEventTransition)
            .where(GlobalTransferEventTransition.event_id == event_id)
            .order_by(GlobalTransferEventTransition.observed_at.asc())
        )
    )
    evidence = list(
        db.scalars(
            select(GlobalTransferEvidence)
            .where(GlobalTransferEvidence.event_id == event_id)
            .order_by(GlobalTransferEvidence.observed_at.asc())
        )
    )
    return {
        "event": {
            "id": row.id,
            "transfer_event_id": row.transfer_event_id,
            "save_scope_key": row.save_scope_key,
            "player_uid": row.player_uid,
            "player_name_original": row.player_name_original,
            "player_name_chinese": row.player_name_chinese,
            "source_club_uid": row.source_club_uid,
            "destination_club_uid": row.destination_club_uid,
            "transfer_type": row.transfer_type,
            "status": row.transaction_status,
            "transfer_date": row.transfer_date.isoformat() if row.transfer_date else None,
            "fee": row.transfer_fee_original,
            "currency": row.currency,
            "verification_status": row.verification_status,
            "evidence_class": row.evidence_class,
            "confidence": row.confidence,
            "is_bilateral": row.is_bilateral,
            "conflict_json": json.loads(row.conflict_json or "{}"),
        },
        "transitions": [
            {
                "from_status": item.from_status,
                "to_status": item.to_status,
                "reason": item.reason,
                "source_type": item.source_type,
                "evidence_class": item.evidence_class,
                "observed_at": item.observed_at.isoformat() if item.observed_at else None,
            }
            for item in transitions
        ],
        "evidence": [
            {
                "source_type": item.source_type,
                "evidence_class": item.evidence_class,
                "payload": json.loads(item.payload_json or "{}"),
                "payload_sha256": item.payload_sha256,
                "observed_at": item.observed_at.isoformat() if item.observed_at else None,
            }
            for item in evidence
        ],
    }


@router.get("/background-sync/summary")
def background_sync_summary(
    db: Session = Depends(get_db), save_id: int | None = Query(default=None)
) -> dict[str, Any]:
    """覆盖范围与真实数量汇总（分母来自真实读取结果，不使用预设值）。"""
    cond = GlobalTransferEvent.fm_save_id == save_id if save_id is not None else None
    total_stmt = select(func.count(GlobalTransferEvent.id))
    status_stmt = select(
        GlobalTransferEvent.transaction_status, func.count(GlobalTransferEvent.id)
    ).group_by(GlobalTransferEvent.transaction_status)
    source_stmt = select(
        GlobalTransferEvent.source_type, func.count(GlobalTransferEvent.id)
    ).group_by(GlobalTransferEvent.source_type)
    if cond is not None:
        total_stmt = total_stmt.where(cond)
        status_stmt = status_stmt.where(cond)
        source_stmt = source_stmt.where(cond)
    total = db.scalar(total_stmt) or 0
    by_status = dict(db.execute(status_stmt).all())
    by_source = dict(db.execute(source_stmt).all())
    return {
        "save_id": save_id,
        "events_total": int(total),
        "by_status": {str(key): int(value) for key, value in by_status.items()},
        "by_source": {str(key): int(value) for key, value in by_source.items()},
        "note": "PENDING/UNKNOWN 属于候选，不得当作已完成转会或已验证交易统计。",
    }
