"""V4.4.0–V4.4.4 市场学习、俱乐部画像、预算引援与交易方案 API。"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import FmSave
from ..services import (
    club_profiles,
    collection_scheduler,
    learning_evaluation,
    market_initialization,
    proposal_optimizer,
    recruitment_advisor,
    transfer_clauses,
    transfer_windows,
)
from .deps import get_active_save, get_current_user, owned_save_or_404

router = APIRouter()


class InitializeIn(BaseModel):
    resume: bool = False


class BudgetIn(BaseModel):
    budget: float | None = Field(default=None, ge=0)
    currency: str = Field(default="EUR", min_length=3, max_length=8)
    wage_budget: float | None = Field(default=None, ge=0)


class RecommendIn(BaseModel):
    budget: float | None = Field(default=None, ge=0)
    currency: str = Field(default="EUR", min_length=3, max_length=8)
    slot: str | None = None
    position_group: str | None = None
    max_age: int | None = Field(default=None, ge=14, le=60)
    limit: int = Field(default=10, ge=1, le=50)
    season: str | None = None


class ProposalIn(BaseModel):
    budget: float | None = Field(default=None, ge=0)
    currency: str = Field(default="EUR", min_length=3, max_length=8)
    wage_budget: float | None = Field(default=None, ge=0)
    # V6.6：谈判目标只影响规则化付款结构，不参与任何历史条款学习。
    negotiation_goal: Literal["balanced", "minimize_upfront", "maximize_acceptance"] = "balanced"


class FeedbackIn(BaseModel):
    structure_type: str
    adopted: bool
    outcome: str | None = None
    actual_fee: float | None = Field(default=None, ge=0)
    actual_terms: dict[str, Any] | None = None
    note: str | None = None


def _save(db: Session, save_id: int | None, user, save: FmSave) -> FmSave:
    return owned_save_or_404(db, save_id, user) if save_id else save


@router.get("/market/learning/status", summary="市场学习状态（窗口/覆盖/行为与价格学习/最近学习）")
def learning_status(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    target = _save(db, save_id, user, save)
    return market_initialization.market_learning_status(db, target.id)


@router.get("/collection/scheduler/status", summary="无人值守采集/学习调度状态")
def scheduler_status(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    target = _save(db, save_id, user, save)
    return {
        "scheduler": collection_scheduler.status(),
        "plan": collection_scheduler.plan(db, target.id),
        "windows": transfer_windows.window_policies(),
    }


@router.post("/collection/scheduler/run", summary="立即执行一次采集/学习排队")
def scheduler_run(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    target = _save(db, save_id, user, save)
    return collection_scheduler.tick(db, save_id=target.id)


@router.post("/market/learning/initialize", summary="开始市场学习（可恢复、幂等）")
def initialize(
    body: InitializeIn | None = None,
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    target = _save(db, save_id, user, save)
    try:
        return market_initialization.initialize_market(db, target.id, resume=bool(body and body.resume))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail={"code": "save_not_found", "message": str(exc)}) from exc


@router.get("/market/windows", summary="最近夏窗/冬窗")
def windows(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    target = _save(db, save_id, user, save)
    return transfer_windows.coverage_summary(db, target.id)


@router.get("/market/coverage", summary="全球市场覆盖")
def coverage(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    target = _save(db, save_id, user, save)
    return transfer_windows.coverage_summary(db, target.id)


@router.get("/market/clauses", summary="原始条款统计（只读，不参与 AI 学习）")
def clauses(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    target = _save(db, save_id, user, save)
    return transfer_clauses.clause_counts(db, target.id)


@router.get("/market/clauses/history", summary="原始条款历史（只读，不是 AI 学习结果）")
def clause_history(
    clause_type: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    target = _save(db, save_id, user, save)
    return {"items": transfer_clauses.clause_history(db, target.id, clause_type=clause_type, limit=limit)}


@router.post("/market/profiles/rebuild", summary="重建俱乐部买卖租画像")
def rebuild_profiles(
    club_ids: list[int] | None = Query(default=None),
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    target = _save(db, save_id, user, save)
    return club_profiles.rebuild_profiles(db, target.id, club_ids=club_ids)


@router.get("/market/clubs/{club_id}/profile", summary="俱乐部交易画像")
def club_profile(
    club_id: int,
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    target = _save(db, save_id, user, save)
    return club_profiles.get_profile(db, target.id, club_id)


@router.get("/market/learning/quality", summary="学习样本量与覆盖")
def learning_quality(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    target = _save(db, save_id, user, save)
    return learning_evaluation.learning_quality(db, target.id)


@router.post("/market/learning/evaluate", summary="离线评估转会价格模型（V6.6 起不再评估条款偏好）")
def evaluate(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    target = _save(db, save_id, user, save)
    return {
        "price_model": learning_evaluation.evaluate_price_model(db, target.id),
        "clause_preferences": None,
        "clause_learning": "DISABLED",
    }


@router.post("/recruitment/budget-aware", summary="有限预算引援推荐")
def budget_aware(
    body: RecommendIn,
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    target = _save(db, save_id, user, save)
    return recruitment_advisor.recommend(
        db,
        target.id,
        slot=body.slot,
        position_group=body.position_group,
        max_age=body.max_age,
        budget=body.budget,
        currency=body.currency,
        limit=body.limit,
        season=body.season,
    )


@router.post("/transfers/{instance_id}/proposals", summary="生成并比较交易方案")
def proposals(
    instance_id: int,
    body: ProposalIn,
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    target = _save(db, save_id, user, save)
    try:
        return proposal_optimizer.generate_proposals(
            db,
            target.id,
            instance_id,
            budget=body.budget,
            currency=body.currency,
            wage_budget=body.wage_budget,
            negotiation_goal=body.negotiation_goal,
        )
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail={"code": "instance_not_found", "message": str(exc)}) from exc


@router.post("/transfers/{instance_id}/proposals/feedback", summary="记录决策反馈（真实结果）")
def proposal_feedback(
    instance_id: int,
    body: FeedbackIn,
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    target = _save(db, save_id, user, save)
    try:
        return proposal_optimizer.record_decision_feedback(
            db,
            target.id,
            instance_id=instance_id,
            structure_type=body.structure_type,
            adopted=body.adopted,
            outcome=body.outcome,
            actual_fee=body.actual_fee,
            actual_terms=body.actual_terms,
            note=body.note,
        )
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail={"code": "instance_not_found", "message": str(exc)}) from exc
