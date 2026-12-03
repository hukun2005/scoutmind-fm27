"""V4.5.5 数据情报审计 API（只读）。

所有数字来自当前数据库真实统计；没有证据的项明确标记 UNKNOWN / NOT_AVAILABLE。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import FmSave
from ..services import data_intelligence, ledger_coverage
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
    save_path: str | None = None,
    include_source_layers: bool = False,
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """可选 ``save_path`` 读取声明行数；``include_source_layers=true`` 只读重解析逐层统计。"""
    return ledger_coverage.audit_ledger(
        db,
        save.id,
        save_path=save_path,
        include_source_layers=include_source_layers,
    )


__all__ = ["router"]
