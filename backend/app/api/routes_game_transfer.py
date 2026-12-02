"""游戏内转会历史直采状态与结果 API（V4.5.2）。

只读接口：

* ``/game-transfer/status``：游戏连接、采集会话、覆盖率、最后同步时间；
* ``/game-transfer/sessions[/{id}/pages|rows]``：采集会话、页面证据与候选行；
* ``/game-transfer/coverage``：覆盖率（分母来自实际发现）；
* ``/game-transfer/discovery``：页面能力探测报告。

控制接口（``/game-transfer/control``）只写一个控制文件，由桌面采集器轮询执行，
不会在 API 进程里直接驱动游戏。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (
    FmSave,
    GameTransferCapturePage,
    GameTransferCaptureRow,
    GameTransferCaptureSession,
)
from ..services.game_transfer_history.checkpoint import CheckpointStore
from ..services.game_transfer_history.config import artifact_root
from ..services.game_transfer_history.coverage import compute_coverage
from ..services.game_transfer_history.discovery import default_discovery_report
from .deps import get_active_save

router = APIRouter()

CONTROL_FILE = "control.json"


def _control_path() -> Path:
    return artifact_root() / CONTROL_FILE


def _session_payload(session: GameTransferCaptureSession) -> dict[str, Any]:
    return {
        "id": session.id,
        "session_key": session.session_key,
        "scope": session.scope,
        "scope_ref": session.scope_ref,
        "season": session.season,
        "window": session.window,
        "status": session.status,
        "pages_captured": session.pages_captured,
        "pages_failed": session.pages_failed,
        "rows_total": session.rows_total,
        "rows_verified": session.rows_verified,
        "rows_partial": session.rows_partial,
        "rows_low": session.rows_low,
        "rows_rejected": session.rows_rejected,
        "started_at": session.started_at.isoformat() if session.started_at else None,
        "finished_at": session.finished_at.isoformat() if session.finished_at else None,
    }


def _row_payload(row: GameTransferCaptureRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "page_id": row.page_id,
        "row_index": row.row_index,
        "player_name": row.player_name,
        "player_uid": row.player_uid,
        "from_club_name": row.from_club_name,
        "to_club_name": row.to_club_name,
        "transfer_date": row.transfer_date.isoformat() if row.transfer_date else None,
        "fee_raw": row.fee_raw,
        "fee_amount": row.fee_amount,
        "fee_currency": row.fee_currency,
        "potential_fee_amount": row.potential_fee_amount,
        "transfer_type": row.transfer_type,
        "status": row.status,
        "direction": row.direction,
        "confidence": row.confidence,
        "verification_status": row.verification_status,
        "reasons": json.loads(row.reasons_json or "[]"),
    }


def _page_payload(page: GameTransferCapturePage) -> dict[str, Any]:
    return {
        "id": page.id,
        "page_key": page.page_key,
        "page_index": page.page_index,
        "season": page.season,
        "window": page.window,
        "scope": page.scope,
        "scope_ref": page.scope_ref,
        "page_type": page.page_type,
        "page_fingerprint": page.page_fingerprint,
        "screenshot_path": page.screenshot_path,
        "screenshot_sha256": page.screenshot_sha256,
        "rows_count": page.rows_count,
        "status": page.status,
        "captured_at": page.captured_at.isoformat() if page.captured_at else None,
        "ocr_excerpt": (page.ocr_text or "")[:1200],
    }


@router.get("/game-transfer/status")
def game_transfer_status(
    save: FmSave = Depends(get_active_save),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sessions = list(
        db.scalars(
            select(GameTransferCaptureSession)
            .where(GameTransferCaptureSession.fm_save_id == save.id)
            .order_by(GameTransferCaptureSession.id.desc())
        )
    )
    checkpoint = CheckpointStore.load(artifact_root() / f"checkpoint-{save.id}.json")
    coverage = compute_coverage(db, save.id, checkpoint_summary=checkpoint.summary())
    discovery = default_discovery_report()
    last_captured = db.scalar(
        select(GameTransferCapturePage.captured_at)
        .where(GameTransferCapturePage.fm_save_id == save.id)
        .order_by(GameTransferCapturePage.captured_at.desc())
        .limit(1)
    )
    return {
        "save": {"id": save.id, "name": save.name},
        "game_connected": bool(sessions),
        "last_sync_at": last_captured.isoformat() if last_captured else None,
        "sessions": [_session_payload(session) for session in sessions[:20]],
        "coverage": coverage,
        "discovery": discovery.to_dict(),
        "control": _read_control(),
        "capability_summary": discovery.to_dict()["status_counts"],
    }


@router.get("/game-transfer/sessions")
def list_sessions(
    save: FmSave = Depends(get_active_save),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sessions = db.scalars(
        select(GameTransferCaptureSession)
        .where(GameTransferCaptureSession.fm_save_id == save.id)
        .order_by(GameTransferCaptureSession.id.desc())
    )
    return {"items": [_session_payload(session) for session in sessions]}


@router.get("/game-transfer/sessions/{session_id}/pages")
def list_pages(
    session_id: int,
    save: FmSave = Depends(get_active_save),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    session = db.get(GameTransferCaptureSession, session_id)
    if session is None or session.fm_save_id != save.id:
        raise HTTPException(status_code=404, detail={"code": "session_not_found", "message": "采集会话不存在"})
    pages = db.scalars(
        select(GameTransferCapturePage)
        .where(GameTransferCapturePage.session_id == session.id)
        .order_by(GameTransferCapturePage.page_index)
    )
    return {"items": [_page_payload(page) for page in pages]}


@router.get("/game-transfer/sessions/{session_id}/rows")
def list_rows(
    session_id: int,
    verification: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    save: FmSave = Depends(get_active_save),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    session = db.get(GameTransferCaptureSession, session_id)
    if session is None or session.fm_save_id != save.id:
        raise HTTPException(status_code=404, detail={"code": "session_not_found", "message": "采集会话不存在"})
    statement = select(GameTransferCaptureRow).where(GameTransferCaptureRow.session_id == session.id)
    if verification:
        statement = statement.where(GameTransferCaptureRow.verification_status == verification.upper())
    rows = db.scalars(statement.order_by(GameTransferCaptureRow.id).limit(limit))
    return {"items": [_row_payload(row) for row in rows]}


@router.get("/game-transfer/coverage")
def coverage(
    save: FmSave = Depends(get_active_save),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    checkpoint = CheckpointStore.load(artifact_root() / f"checkpoint-{save.id}.json")
    return compute_coverage(db, save.id, checkpoint_summary=checkpoint.summary())


@router.get("/game-transfer/discovery")
def discovery() -> dict[str, Any]:
    return default_discovery_report().to_dict()


class ControlRequest(BaseModel):
    action: str
    session_key: str | None = None
    scope: str | None = None
    scope_ref: str | None = None
    season: str | None = None
    window: str | None = None


@router.post("/game-transfer/control")
def control(request: ControlRequest) -> dict[str, Any]:
    action = request.action.lower().strip()
    if action not in {"start", "pause", "resume", "stop"}:
        raise HTTPException(status_code=400, detail={"code": "invalid_action", "message": "不支持的控制动作"})
    payload = {
        "action": action,
        "session_key": request.session_key,
        "scope": request.scope,
        "scope_ref": request.scope_ref,
        "season": request.season,
        "window": request.window,
        "requested_at": datetime.now(timezone.utc).isoformat(),
    }
    path = _control_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "control": payload}


def _read_control() -> dict[str, Any] | None:
    path = _control_path()
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
