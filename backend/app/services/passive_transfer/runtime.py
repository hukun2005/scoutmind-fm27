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
    _engine_factory: Callable[[Any], BackgroundTransferIntelligenceEngine] | None = None
    _last_result: dict[str, Any] | None = field(default=None, repr=False)
    _interval: float = DEFAULT_INTERVAL_SECONDS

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
            self._stop = threading.Event()
            self._thread = threading.Thread(
                target=self._loop, name="scoutmind-passive-sync", daemon=True
            )
            self._thread.start()
            return self.status()

    def _loop(self) -> None:
        while not self._stop.is_set():
            interval = self.config.idle_interval_seconds
            try:
                with SessionLocal() as db:
                    engine = self._new_engine(db)
                    result = engine.tick()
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
            self._stop.wait(interval)

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._stop.set()
            thread = self._thread
            self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=10)
        self._set_enabled(False)
        return self.status()

    def pause(self, reason: str = "user_paused") -> dict[str, Any]:
        """暂停：停止线程但保留检查点；恢复后从断点继续。"""
        with self._lock:
            self._stop.set()
            thread = self._thread
            self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=10)
        self._set_phase("PAUSED", reason)
        return self.status()

    def resume(self) -> dict[str, Any]:
        return self.start()

    def tick_once(self) -> dict[str, Any]:
        with SessionLocal() as db:
            result = self._new_engine(db).tick()
        self._last_result = result
        return result

    # ------------------------------------------------------------------ 查询
    def status(self) -> dict[str, Any]:
        running = bool(self._thread and self._thread.is_alive())
        payload: dict[str, Any] = {
            "engine_version": ENGINE_VERSION,
            "running": running,
            "interval_seconds": self._interval,
            "active_save_configured": bool(self.config.active_save_path),
        }
        state = None
        try:
            with SessionLocal() as db:
                state = db.scalar(select(PassiveSyncState).order_by(PassiveSyncState.updated_at.desc()))
                if state is not None:
                    payload.update(
                        {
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
