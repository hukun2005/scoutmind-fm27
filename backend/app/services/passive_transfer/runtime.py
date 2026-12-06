"""V4.5.6 后台同步运行时：严格的生命周期状态机与按存档绑定的状态。

状态迁移：

    STOPPED → STARTING → RUNNING → STOPPING → STOPPED

* 每次运行有唯一 generation；旧 generation 不允许写入新 generation 的状态；
* 每个线程使用独立 stop event；
* 旧线程未真正退出前，``start()`` 拒绝创建新线程；
* ``stop()`` 超时后保留线程引用、状态保持 ``STOPPING``，不会假装已停止；
* 线程异常连续失败进入 ``FAILED``，但线程继续低频重试（自动恢复）；
* 所有状态查询按 ``fm_save_id`` 绑定：未找到当前存档时不使用“最新一行”推断。
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from sqlalchemy import select

from ...db import SessionLocal
from ...models import FmSave, PassiveSyncState
from ...utils import utcnow
from .engine import (
    ENGINE_VERSION,
    BackgroundSyncConfig,
    BackgroundTransferIntelligenceEngine,
)

DEFAULT_INTERVAL_SECONDS = 120.0

PHASE_STOPPED = "STOPPED"
PHASE_STARTING = "STARTING"
PHASE_RUNNING = "RUNNING"
PHASE_STOPPING = "STOPPING"
PHASE_PAUSED = "PAUSED"
PHASE_FAILED = "FAILED"

#: 连续失败多少次后标记 FAILED（线程仍按最大间隔重试）。
FAILED_AFTER_CONSECUTIVE_ERRORS = 3


@dataclass
class BackgroundSyncRuntime:
    config: BackgroundSyncConfig = field(default_factory=BackgroundSyncConfig.from_env)
    _thread: threading.Thread | None = field(default=None, repr=False)
    _stop: threading.Event = field(default_factory=threading.Event, repr=False)
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)
    #: 单飞锁：后台线程与手动 tick 不允许同时读取同一份存档。
    _tick_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _engine_factory: Callable[[Any], BackgroundTransferIntelligenceEngine] | None = None
    _last_result: dict[str, Any] | None = field(default=None, repr=False)
    _interval: float = DEFAULT_INTERVAL_SECONDS
    #: 线程代次：stop/pause/start 都会递增，旧线程即使尚未退出也不会再执行 tick。
    _generation: int = field(default=0, repr=False)
    #: 进程内生命周期阶段（与数据库里“最近一次 tick”的记录分开）。
    _phase: str = field(default=PHASE_STOPPED, repr=False)
    _phase_reason: str | None = field(default=None, repr=False)

    # ------------------------------------------------------------------ 生命周期
    def _new_engine(self, db: Any) -> BackgroundTransferIntelligenceEngine:
        if self._engine_factory is not None:
            return self._engine_factory(db)
        return BackgroundTransferIntelligenceEngine(db, config=self.config)

    def start(self) -> dict[str, Any]:
        with self._lock:
            thread = self._thread
            if thread is not None and thread.is_alive():
                # 旧线程仍在运行（可能是 stop 超时）：拒绝重复启动，绝不并存两个线程。
                state = self.status()
                return {
                    **state,
                    "started": False,
                    "reason": "上一次同步线程尚未退出，拒绝创建新线程",
                }
            self._thread = None
            self._set_enabled(True)
            self._generation += 1
            generation = self._generation
            stop_event = threading.Event()
            self._stop = stop_event
            self._phase = PHASE_STARTING
            self._phase_reason = "后台同步启动中"
            thread = threading.Thread(
                target=self._loop,
                args=(generation, stop_event),
                name="scoutmind-passive-sync",
                daemon=True,
            )
            self._thread = thread
            thread.start()
        self._write_phase(PHASE_STARTING, "后台同步启动中", generation)
        return {**self.status(), "started": True}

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
        consecutive_errors = 0
        first = True
        try:
            # 使用本线程启动时捕获的 event 与 generation，避免 stop 后立刻 start
            # 把旧线程绑定到新 event 上，导致两个线程并存。
            while not stop_event.is_set() and generation == self._generation:
                if first:
                    self._write_phase(PHASE_RUNNING, "后台同步运行中", generation)
                    first = False
                interval = self.config.idle_interval_seconds
                try:
                    result = self._run_tick()
                    self._last_result = result
                    consecutive_errors = 0
                    interval = float(
                        result.get("next_interval_seconds") or DEFAULT_INTERVAL_SECONDS
                    )
                except Exception as exc:  # noqa: BLE001 - 后台线程不能因单次失败退出
                    consecutive_errors += 1
                    phase = (
                        PHASE_FAILED
                        if consecutive_errors >= FAILED_AFTER_CONSECUTIVE_ERRORS
                        else PHASE_RUNNING
                    )
                    self._last_result = {
                        "phase": phase,
                        "notes": [f"后台线程异常：{type(exc).__name__}: {exc}"],
                        "next_interval_seconds": self.config.max_interval_seconds,
                    }
                    self._write_phase(
                        phase,
                        f"连续失败 {consecutive_errors} 次：{type(exc).__name__}: {exc}",
                        generation,
                    )
                    interval = self.config.max_interval_seconds
                self._interval = max(
                    self.config.min_interval_seconds,
                    min(self.config.max_interval_seconds, interval),
                )
                stop_event.wait(self._interval)
        finally:
            self._on_thread_exit(generation)

    def _on_thread_exit(self, generation: int) -> None:
        """线程真正退出后才清理引用；旧 generation 不写新状态。"""
        current = threading.current_thread()
        with self._lock:
            if self._thread is current:
                self._thread = None
            if generation != self._generation:
                # 已被 stop/pause 取代：保留 STOPPING/PAUSED 由调用方决定。
                return
            self._phase = PHASE_STOPPED
            self._phase_reason = "后台同步线程已退出"
        self._write_phase(PHASE_STOPPED, "后台同步线程已退出", generation)

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._stop.set()
            self._generation += 1
            generation = self._generation
            thread = self._thread
            self._phase = PHASE_STOPPING
            self._phase_reason = "用户请求停止后台同步"
        self._write_phase(PHASE_STOPPING, "用户请求停止后台同步", generation)
        exited = True
        if thread is not None and thread.is_alive():
            thread.join(timeout=10)
            exited = not thread.is_alive()
        if not exited:
            # 超时：保留线程引用，状态保持 STOPPING，禁止重复启动。
            with self._lock:
                if self._thread is thread:
                    self._phase = PHASE_STOPPING
                self._phase_reason = "停止超时：线程仍未退出，保留引用"
            self._write_phase(
                PHASE_STOPPING,
                "停止超时：线程仍未退出，保留引用",
                generation,
            )
            return self.status()
        with self._lock:
            if self._thread is thread:
                self._thread = None
            self._phase = PHASE_STOPPED
            self._phase_reason = "后台同步已停止"
        self._set_enabled(False)
        self._mark_capture_stopped()
        self._write_phase(PHASE_STOPPED, "后台同步已停止", generation)
        return self.status()

    def _mark_capture_stopped(self) -> None:
        """V6.4：后台同步停止时把采集健康标记为 STOPPED（尽力而为，不影响停止流程）。"""
        try:
            from .. import raw_transfer_ledger as raw

            db = SessionLocal()
            try:
                save_ids = list(
                    db.scalars(select(FmSave.id).where(FmSave.is_active.is_(True)))
                )
                for save_id in save_ids:
                    raw.mark_capture_stopped(db, save_id)
                db.commit()
            finally:
                db.close()
        except Exception:  # noqa: BLE001 - 健康标记失败不得阻断停止
            pass

    def pause(self, reason: str = "user_paused") -> dict[str, Any]:
        """暂停：停止线程但保留检查点；恢复后从断点继续。"""
        with self._lock:
            self._stop.set()
            self._generation += 1
            generation = self._generation
            thread = self._thread
            self._phase = PHASE_STOPPING
            self._phase_reason = reason
        exited = True
        if thread is not None and thread.is_alive():
            thread.join(timeout=10)
            exited = not thread.is_alive()
        if not exited:
            self._write_phase(
                PHASE_STOPPING,
                f"暂停超时：{reason}",
                generation,
            )
            return self.status()
        with self._lock:
            if self._thread is thread:
                self._thread = None
            self._phase = PHASE_PAUSED
            self._phase_reason = reason
        self._write_phase(PHASE_PAUSED, reason, generation)
        self._mark_capture_stopped()
        return self.status()

    def resume(self) -> dict[str, Any]:
        return self.start()

    def tick_once(self) -> dict[str, Any]:
        result = self._run_tick()
        self._last_result = result
        return result

    # ------------------------------------------------------------------ 查询
    def status(self, save_id: int | None = None) -> dict[str, Any]:
        with self._lock:
            running = bool(self._thread and self._thread.is_alive())
            payload: dict[str, Any] = {
                "engine_version": ENGINE_VERSION,
                "running": running,
                "generation": self._generation,
                "interval_seconds": self._interval,
                "active_save_configured": bool(self.config.active_save_path),
                "phase": self._phase,
                "phase_reason": self._phase_reason,
                "thread_alive": running,
            }
        try:
            with SessionLocal() as db:
                target = save_id if save_id is not None else self._active_save_id(db)
                if target is None:
                    payload["state_scope"] = "unbound"
                    payload["note"] = (
                        "未找到当前存档；状态查询不会用未过滤的“最新一行”推断当前存档。"
                    )
                else:
                    payload["state_scope"] = "save"
                    payload["save_id"] = target
                    state = db.scalar(
                        select(PassiveSyncState)
                        .where(PassiveSyncState.fm_save_id == target)
                        .order_by(PassiveSyncState.updated_at.desc())
                    )
                    if state is not None:
                        last_tick_age = None
                        if state.last_tick_at is not None:
                            last_tick_age = max(
                                0.0, (utcnow() - state.last_tick_at).total_seconds()
                            )
                        payload.update(
                            {
                                "db_phase": state.phase,
                                "last_tick_age_seconds": (
                                    None
                                    if last_tick_age is None
                                    else round(last_tick_age, 1)
                                ),
                                "stalled": bool(
                                    state.enabled
                                    and last_tick_age is not None
                                    and last_tick_age
                                    > self.config.max_interval_seconds * 2
                                ),
                                "enabled": state.enabled,
                                "identity_status": state.identity_status,
                                "save_scope_key": state.save_scope_key,
                                "game_date": state.game_date.isoformat()
                                if state.game_date
                                else None,
                                "last_tick_at": state.last_tick_at.isoformat()
                                if state.last_tick_at
                                else None,
                                "last_success_at": state.last_success_at.isoformat()
                                if state.last_success_at
                                else None,
                                "last_error": state.last_error,
                                "consecutive_failures": state.consecutive_failures,
                            }
                        )
                        if not running and self._phase == PHASE_STOPPED:
                            # 线程不在运行时，允许用该存档自己的最后阶段展示。
                            payload["phase"] = state.phase
        except Exception as exc:  # noqa: BLE001
            payload["status_error"] = f"{type(exc).__name__}: {exc}"
        if self._last_result:
            payload["last_tick"] = self._last_result
        return payload

    # ------------------------------------------------------------------ 内部
    @staticmethod
    def _active_save_id(db: Any) -> int | None:
        return db.scalar(
            select(FmSave.id)
            .where(FmSave.is_active.is_(True))
            .order_by(FmSave.updated_at.desc(), FmSave.id.desc())
            .limit(1)
        )

    def _bound_state(self, db: Any, save_id: int | None = None) -> PassiveSyncState | None:
        target = save_id if save_id is not None else self._active_save_id(db)
        if target is None:
            return None
        return db.scalar(
            select(PassiveSyncState)
            .where(PassiveSyncState.fm_save_id == target)
            .order_by(PassiveSyncState.updated_at.desc())
        )

    def _set_enabled(self, value: bool) -> None:
        try:
            with SessionLocal() as db:
                state = self._bound_state(db)
                if state is not None:
                    state.enabled = value
                    db.commit()
        except Exception:  # noqa: BLE001 - 元数据不可用不应影响启停
            pass

    def _write_phase(self, phase: str, reason: str, generation: int | None) -> None:
        """写入该存档的阶段；generation 已过期时丢弃（旧线程不能写新状态）。"""
        with self._lock:
            if generation is not None and generation != self._generation:
                return
        try:
            with SessionLocal() as db:
                state = self._bound_state(db)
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
    "FAILED_AFTER_CONSECUTIVE_ERRORS",
    "PHASE_FAILED",
    "PHASE_PAUSED",
    "PHASE_RUNNING",
    "PHASE_STARTING",
    "PHASE_STOPPED",
    "PHASE_STOPPING",
    "BackgroundSyncRuntime",
    "get_background_sync_runtime",
]
