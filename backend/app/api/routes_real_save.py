"""真实存档状态、身份绑定与历史转会还原 API（V4.5.1）。

只读接口：

* ``/save-status/overview``：存档连接状态、历史数据状态、运行状态（普通用户视图）；
* ``/save-identity/binding``：最近一次四层身份匹配结论与逐候选证据；
* ``/transfer-reconstruction/events|summary``：有独立证据支持的历史转会事件；
* ``/club-contract-profiles``：俱乐部合同行为画像（DERIVED，不写回事实库）。

所有金额缺失返回 ``null``；``PARTIALLY_VERIFIED`` 不会显示为“已完成”。
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (
    ContractEvent,
    FmSave,
    ReconstructedTransferEvent,
    SaveBindingRecord,
    SaveSnapshot,
    TransferEvidenceRecord,
)
from ..services.club_contract_profile import build_club_profiles
from ..services.save_watch_runtime import get_save_watch_runtime
from .deps import get_active_save

router = APIRouter()

STATUS_LABELS = {
    "VERIFIED": "已确认",
    "AMBIGUOUS": "无法唯一确定",
    "MISMATCHED": "与游戏不一致",
    "STALE": "存档已变化",
    "MATCHING": "匹配中",
    "DISCOVERED": "已发现",
    "UNAVAILABLE": "不可用",
}

PHASE_LABELS = {
    "WAITING_FOR_GAME": "等待游戏启动",
    "GAME_RUNNING": "游戏运行中，等待存档载入",
    "WAITING_FOR_SAVE": "等待游戏保存",
    "READING": "正在读取新存档",
    "COMPLETED": "读取完成",
    "PAUSED_BY_USER": "已暂停（用户操作中）",
    "IDENTITY_CONFLICT": "存档身份冲突，已停止自动写入",
    "READ_FAILED": "读取失败，正在自动重试",
    "RECOVERING": "正在恢复上次任务",
    "STOPPED": "监控已停止",
}
RATEABLE_STATUSES = {"VERIFIED", "AMBIGUOUS", "MISMATCHED", "STALE", "MATCHING", "DISCOVERED", "UNAVAILABLE"}


def _binding_payload(row: SaveBindingRecord | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {
        "id": row.id,
        "status": row.status,
        "status_label": STATUS_LABELS.get(row.status, row.status),
        "confidence": row.confidence,
        "logical_key": row.logical_key,
        "file_key": row.file_key,
        "runtime_key": row.runtime_key,
        "career_key": row.career_key,
        "file_name": row.source_file_name,
        "file_sha256": row.file_sha256,
        "game_build": row.game_build,
        "game_date": row.game_date,
        "manager_name": row.manager_name,
        "club_name": row.club_name,
        "observed_at": row.observed_at.isoformat() if row.observed_at else None,
        "reasons": json.loads(row.reasons_json or "[]"),
        "can_auto_write": row.status == "VERIFIED",
        "can_read_only": row.status != "UNAVAILABLE",
    }


@router.get("/save-watch/status", summary="后台存档监控状态")
def save_watch_status(save: FmSave = Depends(get_active_save)) -> dict[str, Any]:
    return get_save_watch_runtime().status()


@router.post("/save-watch/start", summary="启动后台存档监控（由桌面运行时调用）")
def save_watch_start(
    save: FmSave = Depends(get_active_save),
    db: Session = Depends(get_db),
    identity_status: str | None = Query(default=None),
) -> dict[str, Any]:
    status = identity_status
    if status is None:
        row = db.scalar(
            select(SaveBindingRecord)
            .where(SaveBindingRecord.fm_save_id == save.id)
            .order_by(SaveBindingRecord.observed_at.desc(), SaveBindingRecord.id.desc())
            .limit(1)
        )
        status = row.status if row else "UNAVAILABLE"
    return get_save_watch_runtime().start(status)


@router.post("/save-watch/stop", summary="停止后台存档监控")
def save_watch_stop(save: FmSave = Depends(get_active_save)) -> dict[str, Any]:
    return get_save_watch_runtime().stop()


@router.post("/save-watch/pause", summary="暂停监控（用户正在操作游戏）")
def save_watch_pause(
    save: FmSave = Depends(get_active_save),
    reason: str = Query(default="user_interaction"),
) -> dict[str, Any]:
    return get_save_watch_runtime().pause(reason)


@router.post("/save-watch/resume", summary="恢复监控")
def save_watch_resume(save: FmSave = Depends(get_active_save)) -> dict[str, Any]:
    return get_save_watch_runtime().resume()


@router.post("/save-watch/tick", summary="立即执行一次监控轮询")
def save_watch_tick(save: FmSave = Depends(get_active_save)) -> dict[str, Any]:
    return get_save_watch_runtime().tick()


@router.get("/save-identity/binding", summary="最近一次存档身份绑定结论")
def latest_binding(
    save: FmSave = Depends(get_active_save),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = db.scalar(
        select(SaveBindingRecord)
        .where(SaveBindingRecord.fm_save_id == save.id)
        .order_by(SaveBindingRecord.observed_at.desc(), SaveBindingRecord.id.desc())
        .limit(1)
    )
    return {
        "save_id": save.id,
        "binding": _binding_payload(row),
        "note": "只有 VERIFIED 允许自动写入；AMBIGUOUS 仅用于只读研究。",
    }


@router.get("/save-status/overview", summary="真实存档与历史数据状态总览")
def save_status_overview(
    save: FmSave = Depends(get_active_save),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    binding = db.scalar(
        select(SaveBindingRecord)
        .where(SaveBindingRecord.fm_save_id == save.id)
        .order_by(SaveBindingRecord.observed_at.desc(), SaveBindingRecord.id.desc())
        .limit(1)
    )
    snapshot = db.scalar(
        select(SaveSnapshot)
        .where(SaveSnapshot.fm_save_id == save.id)
        .order_by(SaveSnapshot.taken_at.desc(), SaveSnapshot.id.desc())
        .limit(1)
    )
    contract_total = int(
        db.scalar(
            select(func.count(ContractEvent.id)).where(ContractEvent.fm_save_id == save.id)
        )
        or 0
    )
    chain_players = int(
        db.scalar(
            select(func.count(func.distinct(ContractEvent.player_uid))).where(
                ContractEvent.fm_save_id == save.id
            )
        )
        or 0
    )
    by_status = db.execute(
        select(ContractEvent.verification_status, func.count(ContractEvent.id))
        .where(ContractEvent.fm_save_id == save.id)
        .group_by(ContractEvent.verification_status)
    ).all()
    reconstructed_total = int(
        db.scalar(
            select(func.count(ReconstructedTransferEvent.id)).where(
                ReconstructedTransferEvent.fm_save_id == save.id
            )
        )
        or 0
    )
    reconstructed_verified = int(
        db.scalar(
            select(func.count(ReconstructedTransferEvent.id)).where(
                ReconstructedTransferEvent.fm_save_id == save.id,
                ReconstructedTransferEvent.verification_status == "VERIFIED",
            )
        )
        or 0
    )
    reconstructed_pending = reconstructed_total - reconstructed_verified
    evidence_total = int(
        db.scalar(
            select(func.count(TransferEvidenceRecord.id)).where(
                TransferEvidenceRecord.fm_save_id == save.id
            )
        )
        or 0
    )

    status = binding.status if binding else "UNAVAILABLE"
    phase = _phase_for(status, snapshot is not None)
    return {
        "save_id": save.id,
        "save_connection": {
            "game_running": None,
            "save_name": binding.source_file_name if binding else None,
            "manager_name": binding.manager_name if binding else None,
            "club_name": binding.club_name if binding else None,
            "game_date": binding.game_date if binding else None,
            "game_build": binding.game_build if binding else None,
            "identity_status": status,
            "identity_label": STATUS_LABELS.get(status, status),
            "last_read_at": snapshot.taken_at.isoformat() if snapshot else None,
            "can_auto_write": status == "VERIFIED",
        },
        "historical_data": {
            "contract_players": chain_players,
            "contract_records": contract_total,
            "contract_verification": {name: int(count) for name, count in by_status},
            "reconstructed_transfers": reconstructed_total,
            "verified_transfers": reconstructed_verified,
            "pending_verification": reconstructed_pending,
            "evidence_records": evidence_total,
            "field_verification": "PARTIALLY_VERIFIED",
            "data_source_note": "合同事件与转会事件分开计数；合同链记录数不等于转会笔数。",
        },
        "run_status": {
            "phase": phase,
            "label": PHASE_LABELS.get(phase, phase),
            "note": "后台监控由桌面运行时托管；此接口只展示最近已知状态。",
        },
        "honesty_note": "PARTIALLY_VERIFIED 不会显示为已完成；未知金额为 null。",
    }


def _phase_for(status: str, has_snapshot: bool) -> str:
    if status == "VERIFIED":
        return "COMPLETED" if has_snapshot else "GAME_RUNNING"
    if status in {"AMBIGUOUS", "MISMATCHED"}:
        return "IDENTITY_CONFLICT"
    if status == "STALE":
        return "WAITING_FOR_SAVE"
    if status == "UNAVAILABLE":
        return "WAITING_FOR_GAME"
    return "WAITING_FOR_SAVE"


@router.get("/transfer-reconstruction/events", summary="查询有证据支持的历史转会")
def list_reconstructed_events(
    save: FmSave = Depends(get_active_save),
    db: Session = Depends(get_db),
    player_uid: str | None = Query(default=None),
    event_type: str | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    statement = select(ReconstructedTransferEvent).where(
        ReconstructedTransferEvent.fm_save_id == save.id
    )
    if player_uid:
        statement = statement.where(ReconstructedTransferEvent.player_uid == player_uid)
    if event_type:
        statement = statement.where(ReconstructedTransferEvent.event_type == event_type)
    if verification_status:
        statement = statement.where(
            ReconstructedTransferEvent.verification_status == verification_status
        )
    rows = db.scalars(
        statement.order_by(ReconstructedTransferEvent.id.desc()).limit(limit)
    ).all()
    total = int(
        db.scalar(
            select(func.count(ReconstructedTransferEvent.id)).where(
                ReconstructedTransferEvent.fm_save_id == save.id
            )
        )
        or 0
    )
    return {
        "save_id": save.id,
        "total": total,
        "returned": len(rows),
        "items": [
            {
                "id": row.id,
                "event_type": row.event_type,
                "player_uid": row.player_uid,
                "player_name": row.player_name,
                "from_club_uid": row.from_club_uid,
                "from_club_name": row.from_club_name,
                "to_club_uid": row.to_club_uid,
                "to_club_name": row.to_club_name,
                "event_date": row.event_date.isoformat() if row.event_date else None,
                "fee_amount": row.fee_amount,
                "fee_currency": row.fee_currency,
                "verification_status": row.verification_status,
                "confidence": row.confidence,
                "reasons": json.loads(row.reasons_json or "[]"),
                "evidence": json.loads(row.evidence_json or "[]"),
            }
            for row in rows
        ],
        "note": "没有独立交易证据的俱乐部变化不会出现在这里；未知金额为 null。",
    }


@router.get("/transfer-reconstruction/summary", summary="历史转会还原统计")
def reconstruction_summary(
    save: FmSave = Depends(get_active_save),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    by_type = db.execute(
        select(ReconstructedTransferEvent.event_type, func.count(ReconstructedTransferEvent.id))
        .where(ReconstructedTransferEvent.fm_save_id == save.id)
        .group_by(ReconstructedTransferEvent.event_type)
    ).all()
    by_status = db.execute(
        select(
            ReconstructedTransferEvent.verification_status,
            func.count(ReconstructedTransferEvent.id),
        )
        .where(ReconstructedTransferEvent.fm_save_id == save.id)
        .group_by(ReconstructedTransferEvent.verification_status)
    ).all()
    known_fee = int(
        db.scalar(
            select(func.count(ReconstructedTransferEvent.id)).where(
                ReconstructedTransferEvent.fm_save_id == save.id,
                ReconstructedTransferEvent.fee_amount.is_not(None),
            )
        )
        or 0
    )
    contract_total = int(
        db.scalar(
            select(func.count(ContractEvent.id)).where(ContractEvent.fm_save_id == save.id)
        )
        or 0
    )
    return {
        "save_id": save.id,
        "by_type": {name: int(count) for name, count in by_type},
        "by_verification": {name: int(count) for name, count in by_status},
        "events_with_known_fee": known_fee,
        "contract_events_total": contract_total,
        "note": "合同事件数不是转会笔数；只有独立证据支持的事件才计入转会。",
    }


@router.get("/club-contract-profiles", summary="俱乐部合同行为画像（DERIVED）")
def club_contract_profiles(
    save: FmSave = Depends(get_active_save),
    db: Session = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    rows = db.scalars(
        select(ContractEvent)
        .where(ContractEvent.fm_save_id == save.id)
        .order_by(ContractEvent.id)
        .limit(20_000)
    ).all()
    events = [
        {
            "event_type": row.event_type,
            "player_uid": row.player_uid,
            "from_club_uid": row.from_club_uid,
            "from_club_name": row.from_club_name,
            "to_club_uid": row.to_club_uid,
            "to_club_name": row.to_club_name,
            "contract_start": row.contract_start,
            "contract_end": row.contract_end,
            "wage": row.wage,
            "verification_status": row.verification_status,
        }
        for row in rows
    ]
    profiles = build_club_profiles(events)
    ordered = sorted(
        profiles.values(), key=lambda item: item.events_considered, reverse=True
    )[:limit]
    return {
        "save_id": save.id,
        "clubs": [profile.to_dict() for profile in ordered],
        "layer": "DERIVED",
        "note": "画像只用于分析；AI 推断不得写回真实事实库，工资不得用于推导转会费。",
    }
