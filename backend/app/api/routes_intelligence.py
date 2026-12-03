"""V4.5.5 数据情报审计 API（只读）。

所有数字来自当前数据库真实统计；没有证据的项明确标记 UNKNOWN / NOT_AVAILABLE。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import FmSave
from ..services import data_intelligence
from .deps import get_active_save

router = APIRouter()


@router.get("/intelligence/audit", summary="当前存档的数据情报审计（转会/条款/AI/货币/后台）")
def audit(
    db: Session = Depends(get_db), save: FmSave = Depends(get_active_save)
) -> dict[str, Any]:
    return data_intelligence.audit_save(db, save.id)


__all__ = ["router"]
