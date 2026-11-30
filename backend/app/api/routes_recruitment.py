"""Recruitment Engine endpoints: scored search, hidden value, comparison and shortlists."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..analytics.recruitment import (
    DIMENSION_WEIGHTS,
    POSITION_TEMPLATES,
    build_shortlist,
    compare_players,
    hidden_value,
    list_shortlists,
    player_score,
    search_recruitment,
    shortlist_detail,
)
from ..db import get_db
from ..models import FmSave
from ..schemas import CompareRequest, RecruitmentSearchRequest, ShortlistRequest
from ..services import recruitment_needs, transfer_fit
from .deps import (
    get_active_save,
    get_current_user,
    instance_in_save_or_404,
    owned_save_or_404,
    shortlist_in_save_or_404,
)

router = APIRouter()


@router.get("/recruitment/model")
def model() -> dict[str, Any]:
    """The position templates and six-dimension weights the engine currently uses."""
    return {
        "position_templates": POSITION_TEMPLATES,
        "dimension_weights": DIMENSION_WEIGHTS,
        "note": "属性权重是初始模型，需结合 FM27 实际字段与角色职责校准，不是官方评分公式",
    }


@router.get("/recruitment/needs", summary="由当前阵容自动生成引援需求")
def needs(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """位置短板、合同到期、高薪低贡献与人员过剩都会生成需求；预算未知不补 0。"""
    return recruitment_needs.build(db, save_id or save.id)


@router.get("/transfer/fit/{instance_id}", summary="七维引援适配评分")
def fit(
    instance_id: int,
    budget: float | None = Query(default=None, ge=0),
    wage_cap: float | None = Query(default=None, ge=0),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Ability/Tactical/Squad Need/Financial/Development/Availability/Data Confidence。"""
    instance_in_save_or_404(db, instance_id, save)
    try:
        return transfer_fit.score(db, save.id, instance_id, budget=budget, wage_cap=wage_cap)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail={"code": "player_not_found", "message": str(exc)}) from exc


@router.get("/transfer/renewal/{instance_id}", summary="续约 vs 出售方案")
def renewal(
    instance_id: int,
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """给出方向、证据与成本未知说明；不自动报价或签约。"""
    instance_in_save_or_404(db, instance_id, save)
    try:
        return transfer_fit.renewal_plan(db, save.id, instance_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail={"code": "player_not_found", "message": str(exc)}) from exc


@router.post("/recruitment/search")
def search(
    body: RecruitmentSearchRequest,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Rank candidates for a slot with the six-dimensional score."""
    target = owned_save_or_404(db, body.save_id, user) if body.save_id is not None else save
    return search_recruitment(
        db,
        target.id,
        slot=body.slot,
        min_age=body.min_age,
        max_age=body.max_age,
        max_value=body.max_value,
        max_wage=body.max_wage,
        min_score=body.min_score,
        exclude_own_club=body.exclude_own_club,
        limit=body.limit,
    )


@router.get("/recruitment/player/{instance_id}")
def player(
    instance_id: int,
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Full scout report for one player: score, dimensions, strengths, risks and cost."""
    instance_in_save_or_404(db, instance_id, save)
    try:
        return player_score(db, save.id, instance_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail={"code": "player_not_found", "message": str(exc)}) from exc


@router.post("/recruitment/compare")
def compare(
    body: CompareRequest,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Compare up to five players with identical weights."""
    target = owned_save_or_404(db, body.save_id, user) if body.save_id is not None else save
    # 每一个 instance_id 都必须属于目标存档；任何一个不属于就整体 404，避免混入他人数据。
    for instance_id in body.instance_ids:
        instance_in_save_or_404(db, instance_id, target)
    result = compare_players(db, target.id, body.instance_ids)
    if result["compared"] != len(set(body.instance_ids)):
        raise HTTPException(
            status_code=404,
            detail={"code": "player_not_found", "message": "有球员不在该存档中"},
        )
    return result


@router.get("/recruitment/hidden-value")
def hidden(
    save_id: int | None = Query(default=None),
    slot: str | None = Query(default=None),
    limit: int = Query(default=15, ge=1, le=100),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Cheap-upside candidates plus the rules that could not be evaluated."""
    return hidden_value(db, save_id or save.id, slot=slot, limit=limit)


@router.get("/recruitment/shortlists")
def shortlists(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Stored shortlists of the save."""
    items = list_shortlists(db, save_id or save.id)
    return {"items": items, "total": len(items)}


@router.get("/recruitment/shortlists/{shortlist_id}")
def shortlist(
    shortlist_id: int,
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """One stored shortlist with its ranked candidates; only the owning save may read it."""
    shortlist_in_save_or_404(db, shortlist_id, save)
    try:
        return shortlist_detail(db, shortlist_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail={"code": "shortlist_not_found", "message": str(exc)}) from exc


@router.post("/recruitment/shortlists", status_code=201)
def create_shortlist(
    body: ShortlistRequest,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Generate a shortlist and store it with its candidates."""
    target = owned_save_or_404(db, body.save_id, user) if body.save_id is not None else save
    result = build_shortlist(
        db,
        target.id,
        name=body.name,
        slot=body.slot,
        role_key=body.role_key,
        budget=body.budget,
        min_age=body.min_age,
        max_age=body.max_age,
        limit=body.limit,
        persist=body.persist,
    )
    db.commit()
    return result
