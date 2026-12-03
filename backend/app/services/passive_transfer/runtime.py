"""V4.5.3 后台同步运行时：把引擎托管在正式进程里（无需手动调用脚本）。

* ``start()`` 启动守护线程，按自适应间隔执行 ``tick()``；
* ``pause()/resume()`` 只切换启用位，不清空检查点；
* 游戏关闭时线程继续低频运行，游戏重新打开后自动恢复读取；
* 任何单次失败都不会终止线程，由引擎记录失败与退避。

Windows Desktop Agent 只需调用 ``POST /background-sync/start``（或本类的 ``start``）
即可完成托管；它不依赖任何游戏界面操作。
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from sqlalchemy import select

from ...models import PassiveSyncState
from ...db import SessionLocal
from ...utils import utcnow
from .engine import (
    ENGINE_VERSION,
    BackgroundSyncConfig,
    BackgroundTransferIntelligenceEngine,
)

DEFAULT_INTERVAL_SECONDS = 120.0


@dataclass
class BackgroundSyncRuntime:
    config: BackgroundSyncConfig = field(default_factory=BackgroundSyncConfig.from_env)
    _thread: threading.Thread | None = field(default=None, repr=False)
    _stop: threading.Event = field(default_factory=threading.Event, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    #: 单飞锁：后台线程与手动 tick 不允许同时读取同一份存档。
    _tick_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _engine_factory: Callable[[Any], BackgroundTransferIntelligenceEngine] | None = None
    _last_result: dict[str, Any] | None = field(default=None, repr=False)
    _interval: float = DEFAULT_INTERVAL_SECONDS
    #: 线程代次：stop/pause/start 都会递增，旧线程即使尚未退出也不会再执行 tick。
    _generation: int = field(default=0, repr=False)

    # ------------------------------------------------------------------ 生命周期
    def _new_engine(self, db: Any) -> BackgroundTransferIntelligenceEngine:
        if self._engine_factory is not None:
            return self._engine_factory(db)
        return BackgroundTransferIntelligenceEngine(db, config=self.config)

    def start(self) -> dict[str, Any]:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return self.status()
            self._set_enabled(True)
            self._generation += 1
            generation = self._generation
            stop_event = threading.Event()
            self._stop = stop_event
            self._thread = threading.Thread(
                target=self._loop,
                args=(generation, stop_event),
                name="scoutmind-passive-sync",
                daemon=True,
            )
            self._thread.start()
            return self.status()

    def _run_tick(self) -> dict[str, Any]:
        """单飞执行一次 tick；已有 tick 在运行时返回 BUSY，不排队堆积。"""
        if not self._tick_lock.acquire(blocking=False):
            return {
                "phase": "BUSY",
                "identity_status": "UNCHANGED",
                "notes": ["上一次同步仍在执行，本轮跳过（单飞保护）"],
                "next_interval_seconds": self.config.min_interval_seconds,
            }
        try:
            with SessionLocal() as db:
                return self._new_engine(db).tick()
        finally:
            self._tick_lock.release()

    def _loop(self, generation: int, stop_event: threading.Event) -> None:
        # 使用本线程启动时捕获的 event，而不是每次读取 self._stop：
        # 否则 stop 后立刻 start 会把旧线程的等待绑定到新 event 上，导致两个线程共存。
        while not stop_event.is_set() and generation == self._generation:
            interval = self.config.idle_interval_seconds
            try:
                result = self._run_tick()
                self._last_result = result
                interval = float(result.get("next_interval_seconds") or DEFAULT_INTERVAL_SECONDS)
                interval = max(self.config.min_interval_seconds, min(self.config.max_interval_seconds, interval))
            except Exception as exc:  # noqa: BLE001 - 后台线程不能因单次失败退出
                self._last_result = {
                    "phase": "ERROR",
                    "notes": [f"后台线程异常：{type(exc).__name__}: {exc}"],
                    "next_interval_seconds": self.config.max_interval_seconds,
                }
                interval = self.config.max_interval_seconds
            self._interval = interval
            stop_event.wait(interval)

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._stop.set()
            self._generation += 1
            thread = self._thread
            self._thread = None
        self._set_phase("STOPPING", "用户请求停止后台同步")
        if thread is not None and thread.is_alive():
            thread.join(timeout=10)
        self._set_enabled(False)
        self._set_phase("STOPPED", "后台同步已停止")
        return self.status()

    def pause(self, reason: str = "user_paused") -> dict[str, Any]:
        """暂停：停止线程但保留检查点；恢复后从断点继续。"""
        with self._lock:
            self._stop.set()
            self._generation += 1
            thread = self._thread
            self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=10)
        self._set_phase("PAUSED", reason)
        return self.status()

    def resume(self) -> dict[str, Any]:
        return self.start()

    def tick_once(self) -> dict[str, Any]:
        result = self._run_tick()
        self._last_result = result
        return result

    # ------------------------------------------------------------------ 查询
    def status(self) -> dict[str, Any]:
        running = bool(self._thread and self._thread.is_alive())
        payload: dict[str, Any] = {
            "engine_version": ENGINE_VERSION,
            "running": running,
            "generation": self._generation,
            "interval_seconds": self._interval,
            "active_save_configured": bool(self.config.active_save_path),
        }
        state = None
        try:
            with SessionLocal() as db:
                state = db.scalar(select(PassiveSyncState).order_by(PassiveSyncState.updated_at.desc()))
                if state is not None:
                    last_tick_age = None
                    if state.last_tick_at is not None:
                        last_tick_age = max(
                            0.0,
                            (utcnow() - state.last_tick_at).total_seconds(),
                        )
                    payload.update(
                        {
                            "last_tick_age_seconds": (
                                None if last_tick_age is None else round(last_tick_age, 1)
                            ),
                            "stalled": bool(
                                state.enabled
                                and last_tick_age is not None
                                and last_tick_age > self.config.max_interval_seconds * 2
                            ),
                            "phase": state.phase,
                            "enabled": state.enabled,
                            "identity_status": state.identity_status,
                            "save_scope_key": state.save_scope_key,
                            "save_id": state.fm_save_id,
                            "game_date": state.game_date.isoformat() if state.game_date else None,
                            "last_tick_at": state.last_tick_at.isoformat() if state.last_tick_at else None,
                            "last_success_at": state.last_success_at.isoformat()
                            if state.last_success_at
                            else None,
                            "last_error": state.last_error,
                            "consecutive_failures": state.consecutive_failures,
                        }
                    )
        except Exception as exc:  # noqa: BLE001
            payload["status_error"] = f"{type(exc).__name__}: {exc}"
        if self._last_result:
            payload["last_tick"] = self._last_result
        payload.setdefault("phase", "STOPPED")
        return payload

    # ------------------------------------------------------------------ 内部
    def _set_enabled(self, value: bool) -> None:
        try:
            with SessionLocal() as db:
                state = db.scalar(select(PassiveSyncState).order_by(PassiveSyncState.updated_at.desc()))
                if state is not None:
                    state.enabled = value
                    db.commit()
        except Exception:  # noqa: BLE001 - 元数据不可用不应影响启停
            pass

    def _set_phase(self, phase: str, reason: str) -> None:
        try:
            with SessionLocal() as db:
                state = db.scalar(select(PassiveSyncState).order_by(PassiveSyncState.updated_at.desc()))
                if state is not None:
                    state.phase = phase
                    state.last_error = reason[:500]
                    db.commit()
        except Exception:  # noqa: BLE001
            pass


_runtime: BackgroundSyncRuntime | None = None
_runtime_lock = threading.Lock()


def get_background_sync_runtime() -> BackgroundSyncRuntime:
    global _runtime
    with _runtime_lock:
        if _runtime is None:
            _runtime = BackgroundSyncRuntime()
        return _runtime


__all__ = [
    "DEFAULT_INTERVAL_SECONDS",
    "BackgroundSyncRuntime",
    "get_background_sync_runtime",
]
