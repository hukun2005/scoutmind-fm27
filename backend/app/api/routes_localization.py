"""中文名称补丁检测与同步 API（V6.6）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..db import get_db
from ..localization import fm_patch

router = APIRouter()


@router.get("/localization/name-patch/status", summary="中文名称补丁检测状态")
def name_patch_status() -> dict[str, Any]:
    """只读取路径与最近一次扫描缓存，不触发全量扫描。"""
    return fm_patch.cached_status()


@router.post("/localization/name-patch/scan", summary="扫描中文名称补丁并同步名称")
def name_patch_scan(
    force: bool = Query(default=False, description="忽略哈希缓存，强制重新解析全部文本文件"),
    apply: bool = Query(default=True, description="把解析到的官方中文名写入应用数据库"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    result = fm_patch.scan_patch(force=force)
    payload = result.summary()
    payload["files"] = [item.to_dict() for item in result.files]
    if apply and result.database_root:
        payload["applied"] = fm_patch.apply_names(db, result)
    return payload
