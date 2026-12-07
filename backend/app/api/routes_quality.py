"""Data-quality rule API (V3.2 SM-066A)."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..analytics.history_pipeline import audit as history_pipeline_audit
from ..analytics.trust import data_trust_summary
from ..models import FmSave, ImportJob, PlayerObservationCanonical
from ..schemas import CanonicalDecisionIn
from ..quality.dedup import build_canonicals, canonical_summary
from ..quality.review import (
    ReviewError, canonical_detail, decide, governance_overview,
    history as review_history, review_queue,
)
from ..quality.rules import rule_catalog, run_quality_rules
from ..services import data_quality as quality_service
from ..services import data_trust as trust_service
from .deps import get_active_save, get_current_user

router = APIRouter()


@router.get("/data-quality/rules", summary="数据质量规则目录")
def quality_rules() -> dict[str, Any]:
    """Return the deterministic rule catalog (read-only)."""
    rules = rule_catalog()
    return {"items": rules, "total": len(rules)}


@router.get("/data-quality/report", summary="数据质量规则报告")
def quality_report(
    import_job_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Run the rule engine for the save (or one import job); never mutates data."""
    if import_job_id is not None:
        job = db.get(ImportJob, import_job_id)
        if job is None or job.fm_save_id != save.id:
            raise HTTPException(status_code=404, detail={"code": "import_not_found", "message": "导入批次不存在"})
    return run_quality_rules(db, save.id, import_job_id=import_job_id)


@router.get("/data-quality/history-pipeline", summary="历史快照 → 成长分析链路审计")
def history_pipeline(
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """逐层统计原始快照/观测点/可分析球员并给出排除原因；只读，不写任何表。"""
    return history_pipeline_audit(db, save.id)


@router.get("/data-quality/canonical/summary", summary="同日观测 canonical 摘要")
def canonical_summary_route(
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Read-only counts for canonical/duplicate governance."""
    return canonical_summary(db, save.id)


@router.post("/data-quality/canonical/scan", summary="评估同日重复/冲突并生成 canonical")
def canonical_scan(
    dry_run: bool = Query(default=True, description="默认只预览；显式 false 才写 canonical 表"),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Never deletes raw snapshots; conflicting groups stay needs_review."""
    return build_canonicals(db, save.id, dry_run=dry_run)


@router.get("/data-quality/canonical", summary="查看 canonical 决策")
def canonical_list(
    status: str | None = Query(default=None, pattern="^(resolved|needs_review)$"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    query = select(PlayerObservationCanonical).where(PlayerObservationCanonical.fm_save_id == save.id)
    if status:
        query = query.where(PlayerObservationCanonical.status == status)
    rows = list(db.scalars(query.order_by(PlayerObservationCanonical.id).limit(limit)))
    return {
        "items": [
            {
                "id": row.id,
                "player_instance_id": row.player_instance_id,
                "game_date": row.game_date.isoformat(),
                "canonical_snapshot_id": row.canonical_snapshot_id,
                "status": row.status,
                "conflict": row.conflict,
                "snapshot_count": row.snapshot_count,
                "distinct_content_count": row.distinct_content_count,
                "reason": row.reason,
            }
            for row in rows
        ],
        "total": len(rows),
    }


@router.get("/data-quality/canonical/review-queue", summary="Canonical 人工审核队列")
def canonical_review_queue(
    status: str | None = Query(default=None),
    player: str | None = Query(default=None, max_length=64),
    game_date: date | None = Query(default=None),
    conflict_type: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    return review_queue(db, save.id, status=status, player_query=player, game_date=game_date,
                        conflict_type=conflict_type, limit=limit, offset=offset)


@router.get("/data-quality/canonical/{canonical_id}/history", summary="Canonical 审核历史")
def canonical_history(
    canonical_id: int,
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    try:
        return review_history(db, save.id, canonical_id)
    except ReviewError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc


@router.post("/data-quality/canonical/{canonical_id}/decision", summary="提交人工 canonical 决策")
def canonical_decision(
    canonical_id: int,
    body: CanonicalDecisionIn,
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
    user=Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return decide(db, save.id, canonical_id, reviewer_user_id=user.id, action=body.action,
                      selected_snapshot_id=body.selected_snapshot_id, reason=body.reason, evidence=body.evidence)
    except ReviewError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc


@router.get("/data-quality/governance/overview", summary="数据治理总览")
def governance_overview_route(
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    return governance_overview(db, save.id)


@router.get("/data-quality/trust", summary="全局数据可信度摘要")
def data_trust_route(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Save-scoped trust vocabulary, coverage and limitations for every key metric."""
    return data_trust_summary(db, save_id or save.id)


@router.get("/data-quality/canonical/{canonical_id}", summary="Canonical 快照差异与时间轴")
def canonical_detail_route(
    canonical_id: int,
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    try:
        return canonical_detail(db, save.id, canonical_id)
    except ReviewError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc


@router.get("/data-quality/fields", summary="五层字段质量报告")
def data_quality_fields(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """逐字段的覆盖/格式/来源验证/AI 资格；只读，未知值不按 0 处理。"""
    return quality_service.field_quality_report(db, save_id or save.id)


@router.get("/data-quality/trust-v2", summary="数据可信度 8 状态视图")
def data_trust_v2_route(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """Verified/Observed/Calculated/Estimated/Inferred/Unknown/Conflict/Stale。"""
    return trust_service.trust_v2(db, save_id or save.id)


@router.get("/data-quality/repairs/preview", summary="可安全修复项预览")
def repairs_preview(
    save_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """只读；被阻断项（如空姓名）永远不会自动修复。"""
    return trust_service.repair_preview(db, save_id or save.id)


@router.post("/data-quality/repairs/apply", summary="应用格式类修复并写审计")
def repairs_apply(
    body: dict[str, Any] = Body(default_factory=dict),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
    user=Depends(get_current_user),
) -> dict[str, Any]:
    """默认只应用可安全修复项；显式传入 candidate_ids 时仅处理这些项。"""
    ids = body.get("candidate_ids")
    if ids is not None and not isinstance(ids, list):
        raise HTTPException(status_code=422, detail={"code": "invalid_candidate_ids", "message": "candidate_ids 必须是数组"})
    return trust_service.apply_repairs(db, save.id, ids, actor=f"user:{user.id}")


@router.get("/data-quality/repairs/history", summary="修复审计历史")
def repairs_history(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    return trust_service.repair_history(db, save.id, limit=limit)


@router.post("/data-quality/repairs/{record_id}/revert", summary="回滚单条修复")
def repairs_revert(
    record_id: int,
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    try:
        return trust_service.revert_repair(db, save.id, record_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail={"code": "repair_revert_rejected", "message": str(exc)}) from exc
