"""V4.5.5 数据情报审计 API（只读）。

所有数字来自当前数据库真实统计；没有证据的项明确标记 UNKNOWN / NOT_AVAILABLE。
V4.5.7：覆盖率审计不再接受客户端传入的任意路径，只读取当前绑定存档。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import FmSave
from ..services import data_intelligence, ledger_coverage
from ..services.save_path_guard import SavePathSecurityError, resolve_active_save_path
from .deps import get_active_save

router = APIRouter()


@router.get("/intelligence/audit", summary="当前存档的数据情报审计（转会/条款/AI/货币/后台）")
def audit(
    db: Session = Depends(get_db), save: FmSave = Depends(get_active_save)
) -> dict[str, Any]:
    return data_intelligence.audit_save(db, save.id)


@router.get(
    "/intelligence/ledger-coverage",
    summary="全球历史转会覆盖率审计（声明行数 vs 实际读取）",
)
def ledger_coverage_audit(
    include_source_layers: bool = False,
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """只读取当前绑定存档；客户端不能指定本地路径。"""
    try:
        bound_path = resolve_active_save_path(save)
    except SavePathSecurityError as exc:
        raise HTTPException(
            status_code=403,
            detail={"code": exc.code, "message": exc.public_message},
        ) from exc
    return ledger_coverage.audit_ledger(
        db,
        save.id,
        save_path=str(bound_path),
        include_source_layers=include_source_layers,
    )


__all__ = ["router"]
