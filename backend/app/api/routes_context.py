"""V4.3.2：统一 Current Club Context API。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import FmSave
from ..services import club_context
from .deps import get_active_save, get_current_user, owned_save_or_404

router = APIRouter()


@router.get("/context/current", summary="当前存档的经理/俱乐部/数据版本上下文")
def current_context(
    save_id: int | None = Query(default=None, description="显式指定存档；默认当前存档"),
    include_versions: bool = Query(default=True, description="是否计算阵容/财务/战术数据版本"),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """所有页面与 Agent 共用的当前上下文；无数据时返回 None 与 warnings，不伪造。"""
    target = save if save_id is None else owned_save_or_404(db, save_id, user)
    return club_context.build(db, target.id, include_versions=include_versions)
