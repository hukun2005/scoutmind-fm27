"""V4.3.2：AI 足球总监九段式简报 API。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import FmSave
from ..services import director_brief
from .deps import get_active_save, get_current_user, owned_save_or_404

router = APIRouter()


@router.get("/director/brief", summary="AI 足球总监九段式结论")
def brief(
    save_id: int | None = Query(default=None, description="显式指定存档；默认当前存档"),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """返回九段结论、证据、置信度与缺失信息；只读，不写业务表。"""
    target = save if save_id is None else owned_save_or_404(db, save_id, user)
    return director_brief.build(db, target.id)
