"""V4.4.6 P0-6 无人值守采集 / 学习调度中心。

调度器只负责**排队**，真正的执行仍由 ``background_scan`` 的有界线程池完成：

* 新存档或从未学习过 → ``MARKET_INIT``（窗口、覆盖、条款、市场知识）；
* 距上次学习超过间隔 → ``MARKET_INIT`` 增量重算；
* 上次学习后有新的真实交易入库 → ``TRANSFER_LEARNING`` 增量学习；
* 同存档同锁键仍活跃时复用现有任务，不重复创建；
* 进程重启、网络中断、任务取消都由 ``background_scan`` 的检查点与终态保护兜底。

默认不自动启动（``SCOUTMIND_COLLECTION_SCHEDULER_ENABLED=0``），测试与本地开发不会
凭空产生后台线程；生产安装在桌面端启动时显式开启。
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import SessionLocal
from ..models import FmSave, Transfer, TransferLearningSession
from ..utils import utcnow
from . import background_scan

logger = logging.getLogger("scoutmind.collection")

MARKET_INIT = background_scan.MARKET_INIT
TRANSFER_LEARNING = background_scan.TRANSFER_LEARNING

_thread: threading.Thread | None = None
_stop = threading.Event()
_lock = threading.Lock()


def _interval() -> timedelta:
    return timedelta(minutes=max(1, int(settings.collection_scheduler_interval_minutes)))


def _new_transfer_since(session: Session, save_id: int, since: datetime | None) -> bool:
    stmt = select(func.count()).select_from(Transfer).where(Transfer.fm_save_id == save_id)
    if since is not None:
        stmt = stmt.where(Transfer.created_at > since)
    return bool(int(session.scalar(stmt) or 0))


def plan(session: Session, save_id: int | None = None) -> list[dict[str, Any]]:
    """计算每个活跃存档当前应该排队的动作；只读，不创建任务。"""
    stmt = select(FmSave).where(FmSave.is_active.is_(True))
    if save_id is not None:
        stmt = select(FmSave).where(FmSave.id == save_id)
    saves = list(session.scalars(stmt))
    now = utcnow()
    rows: list[dict[str, Any]] = []
    for save in saves:
        learning = session.scalar(
            select(TransferLearningSession).where(TransferLearningSession.fm_save_id == save.id)
        )
        last = learning.last_learning_at if learning else None
        actions: list[str] = []
        reason = ""
        if last is None:
            actions.append(MARKET_INIT)
            reason = "尚未完成市场初始化"
        elif now - last >= _interval():
            actions.append(MARKET_INIT)
            reason = f"距上次学习已超过 {int(settings.collection_scheduler_interval_minutes)} 分钟"
        elif _new_transfer_since(session, save.id, last):
            actions.append(TRANSFER_LEARNING)
            reason = "上次学习后有新的真实交易入库"
        rows.append(
            {
                "save_id": save.id,
                "save_name": save.name,
                "actions": actions,
                "reason": reason or "暂无到期任务",
                "last_learning_at": last.isoformat() if last else None,
                "due": bool(actions),
            }
        )
    return rows


def tick(
    session: Session,
    *,
    save_id: int | None = None,
    autostart: bool = True,
) -> dict[str, Any]:
    """执行一次调度：把到期动作排进后台任务队列（幂等）。"""
    created: list[dict[str, Any]] = []
    reused: list[dict[str, Any]] = []
    for row in plan(session, save_id=save_id):
        for action in row["actions"]:
            task, was_reused = background_scan.create_task(
                session, row["save_id"], action, created_by="scheduler", autostart=autostart
            )
            payload = {"save_id": row["save_id"], "task_type": action, "task": task, "reason": row["reason"]}
            (reused if was_reused else created).append(payload)
    return {
        "created": created,
        "reused": reused,
        "checked_at": utcnow().isoformat(),
        "scheduler_enabled": bool(settings.collection_scheduler_enabled),
    }


def start() -> bool:
    """启动守护线程；已启动时返回 False。测试默认不会走到这里。"""
    global _thread
    if not settings.collection_scheduler_enabled:
        return False
    with _lock:
        if _thread is not None and _thread.is_alive():
            return False
        _stop.clear()
        _thread = threading.Thread(target=_loop, name="scoutmind-collection-scheduler", daemon=True)
        _thread.start()
    logger.info(
        "采集调度中心已启动：每 %d 分钟检查一次", int(settings.collection_scheduler_interval_minutes)
    )
    return True


def stop() -> None:
    global _thread
    _stop.set()
    with _lock:
        thread = _thread
        _thread = None
    if thread is not None and thread.is_alive():
        thread.join(timeout=5)


def status() -> dict[str, Any]:
    return {
        "enabled": bool(settings.collection_scheduler_enabled),
        "running": bool(_thread is not None and _thread.is_alive()),
        "interval_minutes": int(settings.collection_scheduler_interval_minutes),
        "tick_seconds": int(settings.collection_scheduler_tick_seconds),
        "note": "调度器只负责排队；执行、重试与取消由后台任务池负责。",
    }


def _loop() -> None:
    tick_seconds = max(5, int(settings.collection_scheduler_tick_seconds))
    while not _stop.wait(tick_seconds):
        session = SessionLocal()
        try:
            result = tick(session)
            if result["created"]:
                logger.info("采集调度创建了 %d 个后台任务", len(result["created"]))
        except Exception:  # noqa: BLE001 - 调度失败不能杀死线程
            session.rollback()
            logger.exception("采集调度执行失败，下一轮继续")
        finally:
            session.close()
