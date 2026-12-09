"""Squad Intelligence endpoints: squad score, position depth, weight profiles and contracts."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..analytics.squad import (
    DEFAULT_WEIGHTS,
    contract_monitoring,
    ensure_profiles,
    normalise_weights,
    position_depth,
    resolve_weights,
    roster,
    squad_overview,
    succession_plan,
    user_club,
)
from ..db import get_db
from ..models import FmSave, TacticalProfile
from ..schemas import SquadWeights, TacticalProfileUpdate
from ..services.manager_career import (
    career_history,
    career_status,
    current_spell,
    manager_identity_state,
    sync_career_with_context,
)
from ..services.squad_diagnostics import (
    capture_diagnostic,
    diagnosis_history,
    diagnosis_status,
    latest_diagnostic,
)
from ..services import squad_development
from ..utils import iso, utcnow
from .deps import get_active_save

router = APIRouter()


@router.get("/squad/roles", summary="阵容角色分层")
def roles(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """主力核心/重要轮换/普通轮换/年轻培养/边缘/可出售；不只依赖 CA。"""
    return squad_development.roles(db, save_id or save.id)


@router.get("/squad/risk-center", summary="阵容风险中心")
def risk_center(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """位置深度、合同、年龄、关键球员依赖、可用性与财务未知项。"""
    return squad_development.risk_center(db, save_id or save.id)


@router.get("/squad/overview")
def overview(
    save_id: int | None = Query(default=None),
    profile: str | None = Query(default=None, description="权重模板 key，如 balanced/contender/rebuild"),
    club_id: int | None = Query(default=None),
    coverage: float | None = Query(default=None, ge=0, le=1),
    depth: float | None = Query(default=None, ge=0, le=1),
    age: float | None = Query(default=None, ge=0, le=1),
    fit: float | None = Query(default=None, ge=0, le=1),
    wage: float | None = Query(default=None, ge=0, le=1),
    potential: float | None = Query(default=None, ge=0, le=1),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Squad score with every component, plus depth, age, wage, contract and succession sections."""
    overrides = {
        key: value
        for key, value in (
            ("coverage", coverage),
            ("depth", depth),
            ("age", age),
            ("fit", fit),
            ("wage", wage),
            ("potential", potential),
        )
        if value is not None
    }
    result = squad_overview(db, save_id or save.id, profile_key=profile, overrides=overrides, club_id=club_id)
    db.commit()
    return result


@router.get("/squad/depth")
def depth(
    save_id: int | None = Query(default=None),
    club_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Position depth table only; cheaper than the full overview."""
    target = save_id or save.id
    players = roster(db, target, club_id)
    rows = position_depth(players)
    return {
        "items": rows,
        "total": len(rows),
        "squad_size": len(players),
        "missing_position": sum(int(row["count"]) for row in rows if row["slot"] == "UNKNOWN"),
    }


@router.get("/squad/diagnostics")
def diagnostics(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """最新诊断快照 + 是否过期 + 变化摘要（用户可见的「上次分析」信息）。"""
    target = save_id or save.id
    return {"status": diagnosis_status(db, target), "latest": latest_diagnostic(db, target)}


@router.post("/squad/diagnostics/capture")
def diagnostics_capture(
    trigger: str = Query(default="manual", description="manual/import/game_date_change/tactic_change/..."),
    force: bool = Query(default=False),
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """捕获一次诊断；输入未变化时不会写新快照。"""
    target = save_id or save.id
    result = capture_diagnostic(db, target, trigger=trigger, force=force)
    db.commit()
    return result


@router.get("/squad/diagnostics/history")
def diagnostics_history(
    save_id: int | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    target = save_id or save.id
    items = diagnosis_history(db, target, limit)
    return {"items": items, "total": len(items)}


@router.get("/squad/career")
def career(
    save_id: int | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """经理任期区间、当前俱乐部与身份是否可归因（UNKNOWN → blocked）。"""
    target = save_id or save.id
    return {
        "status": career_status(db, target),
        "identity": manager_identity_state(db, target),
        "current": current_spell(db, target),
        "history": career_history(db, target, limit),
    }


@router.post("/squad/career/sync")
def career_sync(
    trigger: str = Query(default="manual", description="manual/import/club_switch/..."),
    manager_name: str | None = Query(default=None, description="用户显式提供的经理名；留空则沿用真实证据"),
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """同步一次经理任期；同一俱乐部不会新增区间。俱乐部变化时自动重建诊断。"""
    target = save_id or save.id
    result = sync_career_with_context(db, target, trigger=trigger, manager_name=manager_name)
    db.commit()
    return result


@router.get("/squad/contracts")
def contracts(
    save_id: int | None = Query(default=None),
    club_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Contract expiry buckets for the managed squad."""
    target = save_id or save.id
    from ..analytics.squad import _reference_date  # noqa: PLC2701 - shared reference-date rule

    players = roster(db, target, club_id)
    return contract_monitoring(players, _reference_date(db, target))


@router.get("/squad/succession")
def succession(
    save_id: int | None = Query(default=None),
    club_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Internal successor or external search profile for each ageing key player."""
    players = roster(db, save_id or save.id, club_id)
    items = succession_plan(players)
    return {"items": items, "total": len(items)}


@router.get("/squad/profiles")
def profiles(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Weight profiles of the save, with the effective normalised weights."""
    from ..analytics.squad import profile_payload

    rows = ensure_profiles(db, save_id or save.id)
    db.commit()
    items = [profile_payload(row) for row in rows]
    return {"items": items, "total": len(items), "default_weights": DEFAULT_WEIGHTS}


@router.put("/squad/profiles")
def upsert_profile(
    body: TacticalProfileUpdate,
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Create or update one weight profile. Weights are normalised to sum to one."""
    target = save_id or save.id
    ensure_profiles(db, target)
    row = db.query(TacticalProfile).filter_by(fm_save_id=target, key=body.key).one_or_none()
    weights = normalise_weights({**DEFAULT_WEIGHTS, **body.weights.overrides()})
    if row is None:
        row = TacticalProfile(fm_save_id=target, key=body.key)
        db.add(row)
    row.name = body.name
    row.description = body.description
    row.weight_coverage = weights["coverage"]
    row.weight_depth = weights["depth"]
    row.weight_age = weights["age"]
    row.weight_fit = weights["fit"]
    row.weight_wage = weights["wage"]
    row.weight_potential = weights["potential"]
    row.is_default = body.is_default
    if body.is_default:
        for other in db.query(TacticalProfile).filter_by(fm_save_id=target).all():
            if other.key != body.key:
                other.is_default = False
    db.commit()
    db.refresh(row)
    from ..analytics.squad import profile_payload

    return profile_payload(row)


@router.get("/squad/weights")
def weights_preview(
    save_id: int | None = Query(default=None),
    profile: str | None = Query(default=None),
    coverage: float | None = Query(default=None, ge=0, le=1),
    depth: float | None = Query(default=None, ge=0, le=1),
    age: float | None = Query(default=None, ge=0, le=1),
    fit: float | None = Query(default=None, ge=0, le=1),
    wage: float | None = Query(default=None, ge=0, le=1),
    potential: float | None = Query(default=None, ge=0, le=1),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Show the weights a request would use before applying them."""
    overrides = SquadWeights(
        coverage=coverage, depth=depth, age=age, fit=fit, wage=wage, potential=potential
    ).overrides()
    weights, profile_payload = resolve_weights(db, save_id or save.id, profile, overrides)
    db.commit()
    return {"weights": weights, "profile": profile_payload, "resolved_at": iso(utcnow())}


@router.get("/squad/club")
def club(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """The club treated as the managed squad, so the UI can tell the user whose squad it analyses."""
    target = save_id or save.id
    found = user_club(db, target)
    if found is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "user_club_missing", "message": "该存档没有标记为「我的俱乐部」的球队"},
        )
    return {
        "id": found.id,
        "name": found.name,
        "name_zh": found.name_zh,
        "league": found.league,
        "nation": found.nation,
        "reputation": found.reputation,
    }
