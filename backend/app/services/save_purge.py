"""安全删除 ScoutMind 应用内部的存档数据（V6.6）。

边界（与任务书 §7 一致）：

* 只删除本应用数据库里属于该 ``fm_saves.id`` 的数据；
* 绝不触碰 FM27 原始存档、游戏数据库或爆棚补丁；
* 当前活动存档、仍有运行中导入任务的存档不允许删除；
* 删除按外键依赖倒序执行，失败整体回滚，不留下半删状态。
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import models
from ..config import settings

#: 子表 → 归属键。它们没有 ``fm_save_id``，必须通过实例 / 快照 / 任务间接清理。
_CHILD_KEYS: dict[str, str] = {
    "import_rows": "import_job_id",
    "player_snapshots": "player_instance_id",
    "player_attribute_values": "player_snapshot_id",
    "watchlist_items": "player_instance_id",
    "player_valuations": "player_instance_id",
    "player_scores": "player_instance_id",
    "player_availability": "player_instance_id",
    "player_statistics": "player_instance_id",
    "recruitment_shortlist_items": "player_instance_id",
}


def _model_by_table() -> dict[str, type]:
    mapping: dict[str, type] = {}
    for value in vars(models).values():
        table = getattr(value, "__table__", None)
        if table is not None and hasattr(value, "__tablename__"):
            mapping.setdefault(value.__tablename__, value)
    return mapping


def _save_scoped_names() -> set[str]:
    names: set[str] = set()
    for value in vars(models).values():
        table = getattr(value, "__table__", None)
        if table is not None and "fm_save_id" in table.columns:
            names.add(table.name)
    return names


def purge_save(session: Session, save_id: int) -> dict[str, int]:
    """删除一个非活动存档的全部应用内数据，返回逐表删除行数。"""
    model_by_table = _model_by_table()
    scoped = _save_scoped_names()
    instance_ids = select(models.PlayerInstance.id).where(models.PlayerInstance.fm_save_id == save_id)
    snapshot_ids = select(models.PlayerSnapshot.id).where(
        models.PlayerSnapshot.player_instance_id.in_(instance_ids)
    )
    job_ids = select(models.ImportJob.id).where(models.ImportJob.fm_save_id == save_id)

    deleted: dict[str, int] = {}
    # 反向外键依赖顺序：子表先删，父表后删。
    for table in reversed(models.Base.metadata.sorted_tables):
        name = table.name
        model = model_by_table.get(name)
        if model is None:
            continue
        if name in scoped:
            condition = model.fm_save_id == save_id
        elif name in _CHILD_KEYS:
            key = _CHILD_KEYS[name]
            if key == "import_job_id":
                condition = model.import_job_id.in_(job_ids)
            elif key == "player_snapshot_id":
                condition = model.player_snapshot_id.in_(snapshot_ids)
            else:
                condition = model.player_instance_id.in_(instance_ids)
        else:
            continue
        result = session.execute(delete(model).where(condition))
        if result.rowcount:
            deleted[name] = int(result.rowcount)

    save = session.get(models.FmSave, save_id)
    if save is not None:
        session.delete(save)
        session.flush()
        deleted["fm_saves"] = 1
    return deleted


def purge_save_files(save_id: int) -> dict[str, Any]:
    """删除应用为某存档保存的原始扫描副本（``data/raw/<save_id>``）。

    只允许删除 ``data_dir`` 内部目录；路径越界时拒绝执行并如实报告。
    """
    data_dir = Path(settings.data_dir).resolve()
    target = (data_dir / "raw" / str(save_id)).resolve()
    if data_dir not in target.parents:
        return {"deleted": False, "path": str(target), "reason": "路径不在应用数据目录内，已拒绝"}
    if not target.exists():
        return {"deleted": False, "path": str(target), "reason": "没有原始副本目录"}
    shutil.rmtree(target)
    return {"deleted": True, "path": str(target)}


def save_delete_preview(session: Session, save_id: int) -> dict[str, Any]:
    """删除前的影响范围：只统计应用内部数据。"""
    players = session.scalar(
        select(func.count()).select_from(models.PlayerInstance).where(
            models.PlayerInstance.fm_save_id == save_id
        )
    )
    snapshots = session.scalar(
        select(func.count())
        .select_from(models.PlayerSnapshot)
        .join(models.PlayerInstance, models.PlayerInstance.id == models.PlayerSnapshot.player_instance_id)
        .where(models.PlayerInstance.fm_save_id == save_id)
    )
    transfers = session.scalar(
        select(func.count()).select_from(models.Transfer).where(models.Transfer.fm_save_id == save_id)
    )
    jobs = session.scalar(
        select(func.count()).select_from(models.ImportJob).where(models.ImportJob.fm_save_id == save_id)
    )
    return {
        "players": int(players or 0),
        "snapshots": int(snapshots or 0),
        "transfers": int(transfers or 0),
        "import_jobs": int(jobs or 0),
        "deletes_fm27_save_file": False,
        "deletes_patch_files": False,
    }
