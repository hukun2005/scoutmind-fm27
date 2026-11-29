"""Player Development endpoints: growth timeline, advice, outlook and the development board."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..analytics.development import development_board, growth_profile
from ..db import get_db
from ..models import FmSave
from ..services import squad_development
from .deps import get_active_save, get_current_user, instance_owned_or_404

router = APIRouter()


@router.get("/development/plan", summary="培养优先级与租借建议")
def plan(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """没有两个独立观测点时只给「待观察」，不给成长趋势。"""
    return squad_development.development_plan(db, save_id or save.id)


@router.get("/development/board")
def board(
    save_id: int | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=200),
    min_age: int | None = Query(default=23, ge=10, le=60),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Players with at least two snapshots, ordered by growth rate."""
    return development_board(db, save_id or save.id, limit=limit, min_age=min_age)


@router.get("/development/player/{instance_id}")
def player(
    instance_id: int,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
) -> dict[str, Any]:
    """Growth timeline, rate, advice and outlook for one player."""
    instance_owned_or_404(db, instance_id, user)
    try:
        return growth_profile(db, instance_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail={"code": "player_not_found", "message": str(exc)}) from exc
