"""V4.3 Phase 6：决策学习与历史复盘 API。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import FmSave
from ..services.decision_learning import (
    adopt_decision,
    decision_history,
    decision_review,
    record_outcome,
)
from .deps import get_active_save

router = APIRouter()


class AdoptRequest(BaseModel):
    """采纳一条建议；备注只用于人工追溯。"""

    note: str | None = Field(default=None, max_length=256)


class OutcomeRequest(BaseModel):
    """记录一条建议的真实结果；成交金额未知时留空，绝不补 0。"""

    outcome: str = Field(pattern="^(completed|rejected|cancelled|negotiating|unknown)$")
    amount: float | None = Field(default=None, ge=0)
    note: str | None = Field(default=None, max_length=256)


def _invalid(exc: ValueError) -> HTTPException:
    message = str(exc)
    if "不存在" in message:
        return HTTPException(status_code=404, detail={"code": "decision_not_found", "message": message})
    return HTTPException(status_code=422, detail={"code": "invalid_decision", "message": message})


@router.get("/decisions")
def decisions(
    save_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """建议—采纳—结果 的历史记录。"""
    target = save_id or save.id
    items = decision_history(db, target, limit)
    return {"items": items, "total": len(items)}


@router.get("/decisions/review")
def review(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """历史复盘：采纳率、真实结果与置信度分层；样本不足时明确 insufficient。"""
    target = save_id or save.id
    return decision_review(db, target)


@router.post("/decisions/{decision_id}/adopt")
def adopt(
    decision_id: int,
    body: AdoptRequest | None = None,
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """标记用户采纳；旧俱乐部任期的建议会被拒绝，要求重新分析。"""
    target = save_id or save.id
    try:
        return adopt_decision(db, target, decision_id, note=body.note if body else None)
    except ValueError as exc:
        raise _invalid(exc) from exc


@router.post("/decisions/{decision_id}/outcome")
def outcome(
    decision_id: int,
    body: OutcomeRequest,
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """记录真实结果；球员维度会复用 transfer_feedback 的学习链路。"""
    target = save_id or save.id
    try:
        return record_outcome(
            db,
            target,
            decision_id,
            outcome=body.outcome,
            amount=body.amount,
            note=body.note,
        )
    except ValueError as exc:
        raise _invalid(exc) from exc
