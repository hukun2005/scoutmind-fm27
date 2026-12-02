"""后台监控运行时（V4.5.1）。

把 :class:`SaveWatchSupervisor` 托管在正式进程里，而不是要求用户手动运行 Python 脚本：

* 后端进程可通过 ``/save-watch/start`` 启动一个后台线程；
* 桌面 Agent 可以在启动时调用同一接口，或直接复用本类；
* 停止时保存状态，重启后 ``SaveWatchSupervisor`` 自动恢复。

本运行时只负责生命周期与增量调度；合同链读取由注入的 ``reader`` 完成
（默认 ``None``，只观察存档变化，不读取数据）。
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .save_discovery import SaveDiscoveryService
from .save_snapshot import SaveSnapshotService
from .save_watch import SaveWatchService
from .save_watch_supervisor import SaveWatchSupervisor

DEFAULT_INTERVAL_SECONDS = 30.0


def _split_dirs(value: str | None) -> tuple[str, ...] | None:
    if not value:
        return None
    parts = tuple(part.strip() for part in value.split(";") if part.strip())
    return parts or None


@dataclass
class SaveWatchRuntimeConfig:
    directories: tuple[str, ...] | None = None
    data_dir: str | Path = "data/save-watch"
    interval_seconds: float = DEFAULT_INTERVAL_SECONDS
    reader: Callable[[Path], Any] | None = None

    @classmethod
    def from_env(cls) -> "SaveWatchRuntimeConfig":
        return cls(
            directories=_split_dirs(os.environ.get("SCOUTMIND_SAVE_DIRS")),
            data_dir=os.environ.get("SCOUTMIND_SAVE_WATCH_DIR", "data/save-watch"),
            interval_seconds=float(
                os.environ.get("SCOUTMIND_SAVE_WATCH_INTERVAL", DEFAULT_INTERVAL_SECONDS)
            ),
        )


@dataclass
class SaveWatchRuntime:
    config: SaveWatchRuntimeConfig = field(default_factory=SaveWatchRuntimeConfig.from_env)
    _supervisor: SaveWatchSupervisor | None = field(default=None, repr=False)
    _thread: threading.Thread | None = field(default=None, repr=False)
    _stop_event: threading.Event = field(default_factory=threading.Event, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _identity_status: str | None = None

    def _ensure_supervisor(self) -> SaveWatchSupervisor:
        if self._supervisor is not None:
            return self._supervisor
        data_dir = Path(self.config.data_dir)
        data_dir.mkdir(parents=True, exist_ok=True)
        discovery = SaveDiscoveryService(directories=self.config.directories)
        snapshot_service = SaveSnapshotService(data_dir / "snapshots")
        watch = SaveWatchService(
            discovery,
            snapshot_service,
            interval_seconds=self.config.interval_seconds,
            state_path=data_dir / "watch-state.json",
        )
        self._supervisor = SaveWatchSupervisor(
            watch=watch,
            state_path=data_dir / "supervisor-state.json",
            reader=self.config.reader,
            identity_status=self._identity_status,
        )
        return self._supervisor

    def start(self, identity_status: str | None = None) -> dict[str, Any]:
        with self._lock:
            self._identity_status = identity_status
            supervisor = self._ensure_supervisor()
            supervisor.set_identity_status(identity_status)
            if self._thread is not None and self._thread.is_alive():
                return supervisor.status()
            self._stop_event = threading.Event()
            self._thread = threading.Thread(
                target=self._loop,
                name="scoutmind-save-watch",
                daemon=True,
            )
            self._thread.start()
            return supervisor.status()

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self._ensure_supervisor().tick()
            except Exception:  # noqa: BLE001 - 后台线程不能因单次失败退出
                pass
            self._stop_event.wait(max(1.0, self.config.interval_seconds))

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._stop_event.set()
            thread = self._thread
            self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=5)
        supervisor = self._ensure_supervisor()
        return supervisor.stop()

    def pause(self, reason: str = "user_interaction") -> dict[str, Any]:
        return self._ensure_supervisor().pause_for_user(reason)

    def resume(self) -> dict[str, Any]:
        return self._ensure_supervisor().resume()

    def tick(self) -> dict[str, Any]:
        return self._ensure_supervisor().tick()

    def status(self) -> dict[str, Any]:
        if self._supervisor is None:
            return {
                "phase": "STOPPED",
                "label": "监控未启动",
                "running": False,
                "service_version": "save-watch-runtime/v1",
            }
        payload = self._supervisor.status()
        payload["running"] = bool(self._thread and self._thread.is_alive())
        payload["interval_seconds"] = self.config.interval_seconds
        return payload


_runtime: SaveWatchRuntime | None = None
_runtime_lock = threading.Lock()


def get_save_watch_runtime() -> SaveWatchRuntime:
    global _runtime
    with _runtime_lock:
        if _runtime is None:
            _runtime = SaveWatchRuntime()
        return _runtime


__all__ = [
    "DEFAULT_INTERVAL_SECONDS",
    "SaveWatchRuntime",
    "SaveWatchRuntimeConfig",
    "get_save_watch_runtime",
]
