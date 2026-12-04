"""V4.5.7 自动扫描监督器：游戏重启或存档载入后自动扫描并导入。

设计约束（与任务书一致）：

* **只读**：本模块只读取进程名、存档文件元数据与数据库里的存档身份，不修改存档。
* **不擅自定义当前存档**：自动扫描只针对“已由用户确认过身份、且仍是最近写入候选”的存档文件；
  只有一个存档且从未确认过身份时，仍要求用户手动同步一次。
* **不重复扫描**：同一进程 + 同一存档文件（大小/写入时间）只成功扫描一次；用户保存后文件变化才再次扫描。
* **失败退避**：游戏刚启动、存档尚未载入（读取器返回“存档尚未完全载入”）时按 60/120/300 秒退避重试；
  构建未验证、读取器缺失等永久性失败不重试，直到游戏/存档指纹变化。

监督器线程由后端启动事件拉起；开发与测试环境（未冻结的源码进程）默认关闭，
可通过 ``SCOUTMIND_AUTO_SCAN=1`` 显式开启。
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import logging
import os
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from sqlalchemy import select

from ..config import settings
from ..db import SessionLocal
from ..models import FmSave, SaveIdentity
from . import live_scan
from .game_detection import GameDetection, detect_game

logger = logging.getLogger("scoutmind.auto-scan")

INTERVAL_SECONDS = 20.0
#: 游戏已启动但存档尚未载入时的重试间隔（秒）；用尽后固定为最后一档。
RETRY_DELAYS_SECONDS = (60.0, 120.0, 300.0)
STATE_FILE_NAME = "auto-scan-state.json"
ENV_FLAG = "SCOUTMIND_AUTO_SCAN"
_ACTIVE_STATES = {"starting", "scanning", "importing"}
#: 这些失败说明“读取器或构建本身不可用”，重试也不会成功；其余失败按“游戏还没准备好”退避重试。
_PERMANENT_MARKERS = (
    "构建不在已验证列表",
    "未找到本机读取器",
    "读取器没有返回存档身份信息",
    "没有提供可登记的存档文件证据",
)


def enabled() -> bool:
    """是否启用自动扫描：显式环境变量优先，否则只在打包后的桌面进程中默认开启。"""
    raw = (os.environ.get(ENV_FLAG) or "").strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    return bool(getattr(sys, "frozen", False))


def _now_iso(value: float | None = None) -> str:
    moment = datetime.fromtimestamp(value, timezone.utc) if value is not None else datetime.now(timezone.utc)
    return moment.isoformat()


def _state_path() -> Path:
    return settings.data_dir / STATE_FILE_NAME


def _read_state(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_state(path: Path, payload: dict[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, path)
    except OSError as exc:  # 状态文件只用于去重，写失败不能打断同步
        logger.warning("自动扫描状态写入失败：%s", exc)


def _is_rolling_backup(name: str) -> bool:
    lowered = name.lower()
    return "backup" in lowered or lowered.endswith(".bak")


def _candidates() -> list[dict[str, Any]]:
    """候选存档文件（已排除滚动备份），按写入时间倒序。"""
    try:
        items = live_scan.list_save_files()
    except Exception:  # noqa: BLE001 - 目录不可读时视为没有候选
        return []
    return [item for item in items if not _is_rolling_backup(str(item.get("name") or ""))]


def _fingerprint(game: GameDetection, candidate: dict[str, Any] | None) -> str:
    """触发指纹：进程号 + 存档文件大小/写入时间；任一变化都代表需要重新扫描。"""
    pid = game.pid if game.running else None
    if candidate is None:
        return ""
    return "|".join(
        [
            str(pid),
            str(candidate.get("path") or ""),
            str(candidate.get("size") or ""),
            str(candidate.get("modified_at") or ""),
        ]
    )


def _stable_file_fingerprint(path: str) -> str | None:
    """与读取器一致的存档稳定指纹（卷序列号 + FileId），用于确认“还是同一份存档”。

    读取器实现见 ``live-reader/.../SaveFileProbe.cs``：``si:v1:file:<sha256>``。
    内容随保存变化，但卷序列号 + FileId 不变，因此可用于跨保存识别同一存档。
    """
    if os.name != "nt":
        return None
    try:
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        class _FileTime(ctypes.Structure):
            _fields_ = [("low", wintypes.DWORD), ("high", wintypes.DWORD)]

        class _ByHandleFileInformation(ctypes.Structure):
            _fields_ = [
                ("attributes", wintypes.DWORD),
                ("creation_time", _FileTime),
                ("last_access_time", _FileTime),
                ("last_write_time", _FileTime),
                ("volume_serial", wintypes.DWORD),
                ("size_high", wintypes.DWORD),
                ("size_low", wintypes.DWORD),
                ("links", wintypes.DWORD),
                ("file_index_high", wintypes.DWORD),
                ("file_index_low", wintypes.DWORD),
            ]

        kernel32.CreateFileW.restype = ctypes.c_void_p
        kernel32.CreateFileW.argtypes = [
            ctypes.c_wchar_p,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
        ]
        kernel32.GetFileInformationByHandle.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(_ByHandleFileInformation),
        ]
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]

        handle = kernel32.CreateFileW(
            str(path),
            0x80000000,  # GENERIC_READ
            0x1 | 0x2 | 0x4,  # FILE_SHARE_READ | WRITE | DELETE，不干扰游戏
            None,
            3,  # OPEN_EXISTING
            0x80,  # FILE_ATTRIBUTE_NORMAL
            None,
        )
        if handle in (None, ctypes.c_void_p(-1).value):
            return None
        try:
            info = _ByHandleFileInformation()
            if not kernel32.GetFileInformationByHandle(handle, ctypes.byref(info)):
                return None
        finally:
            kernel32.CloseHandle(handle)
        volume = f"{info.volume_serial:08X}"
        file_id = f"{(info.file_index_high << 32) | info.file_index_low:016X}"
        digest = hashlib.sha256(f"save-file|{volume}|{file_id}".encode("utf-8")).hexdigest()
        return f"si:v1:file:{digest}"
    except OSError:
        return None


def _resolve_save(candidate: dict[str, Any]) -> tuple[int | None, str]:
    """确认候选存档属于哪个已确认的存档记录；不能确认时返回原因，绝不猜测。"""
    try:
        with SessionLocal() as db:
            save = db.scalar(
                select(FmSave)
                .where(FmSave.is_active.is_(True))
                .order_by(FmSave.id.asc())
                .limit(1)
            )
            if save is None:
                return None, "尚未创建存档记录，请先手动同步一次"
            identity = db.scalar(
                select(SaveIdentity)
                .where(
                    SaveIdentity.fm_save_id == save.id,
                    SaveIdentity.identity_status == "verified",
                )
                .order_by(SaveIdentity.id.desc())
                .limit(1)
            )
            if identity is None:
                return None, "首次使用请先点击「同步游戏数据」确认存档身份，之后即可自动同步"
            expected = str(identity.identity_fingerprint or "")
            if not expected.startswith("si:v1:file:"):
                return None, "当前存档身份不是文件指纹，已跳过自动同步；请手动同步一次"
            actual = _stable_file_fingerprint(str(candidate.get("path") or ""))
            if actual is None:
                return None, "无法读取存档文件的稳定标识，已跳过自动同步"
            if actual != expected:
                return None, "检测到的存档与已确认身份不一致；请在数据中心确认当前存档后再同步"
            return int(save.id), ""
    except Exception as exc:  # noqa: BLE001 - 数据库不可用时只跳过本轮
        return None, f"无法读取存档身份：{exc}"


def _retryable(message: str) -> bool:
    """构建/读取器不可用属于永久失败；其余（存档未载入、游戏刚启动、超时）都会重试。"""
    return not any(marker in message for marker in _PERMANENT_MARKERS)


class AutoScanRuntime:
    """后台监督器：检测游戏/存档变化并调用 ``live_scan``。"""

    def __init__(
        self,
        *,
        state_path: Path | None = None,
        interval: float = INTERVAL_SECONDS,
        game_provider: Callable[[], GameDetection] | None = None,
        candidate_provider: Callable[[], list[dict[str, Any]]] | None = None,
        save_resolver: Callable[[dict[str, Any]], tuple[int | None, str]] | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.interval = max(5.0, float(interval))
        self._path = state_path or _state_path()
        self._persisted = _read_state(self._path)
        self._game_provider = game_provider or (lambda: detect_game(force=True))
        self._candidate_provider = candidate_provider or _candidates
        self._save_resolver = save_resolver or _resolve_save
        self._pending: dict[str, Any] | None = None
        self._attempts = 0
        self._next_attempt_at = 0.0
        self._observed_scan_state: str | None = None
        self._last: dict[str, Any] = {
            "phase": "idle",
            "message": "尚未检查",
            "candidate": None,
            "updated_at": None,
        }

    # ------------------------------------------------------------------ 生命周期
    def start(self) -> bool:
        if not enabled():
            return False
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            self._stop = threading.Event()
            stop = self._stop
            thread = threading.Thread(
                target=self._loop,
                args=(stop,),
                name="scoutmind-auto-scan",
                daemon=True,
            )
            self._thread = thread
            thread.start()
        return True

    def stop(self) -> None:
        with self._lock:
            thread = self._thread
            self._thread = None
            self._stop.set()
        if thread is not None and thread.is_alive():
            thread.join(timeout=5)

    def _loop(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                self.tick()
            except Exception:  # noqa: BLE001 - 轮询线程不能因单次异常退出
                logger.warning("自动扫描轮询异常", exc_info=True)
            stop.wait(self.interval)

    # ------------------------------------------------------------------ 状态
    def status(self) -> dict[str, Any]:
        scan = live_scan.status()
        with self._lock:
            payload = dict(self._last)
            payload.update(
                {
                    "enabled": enabled(),
                    "running": bool(self._thread and self._thread.is_alive()),
                    "interval_seconds": self.interval,
                    "next_attempt_at": _now_iso(self._next_attempt_at) if self._next_attempt_at else None,
                    "last_success": self._persisted.get("last_success"),
                    "last_attempt": self._persisted.get("last_attempt"),
                    "pending": dict(self._pending) if self._pending else None,
                    "save_watch": {
                        "state": scan.get("state"),
                        "stage": scan.get("stage"),
                    },
                }
            )
            return payload

    def _publish(
        self,
        phase: str,
        message: str,
        candidate: dict[str, Any] | None = None,
        *,
        now: float | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            self._last = {
                "phase": phase,
                "message": message,
                "candidate": candidate,
                "updated_at": _now_iso(now),
            }
            return self.status()

    # ------------------------------------------------------------------ 一轮检查
    def tick(self, now: float | None = None) -> dict[str, Any]:
        moment = time.time() if now is None else float(now)
        if not enabled():
            return self._publish("disabled", "自动同步未启用")

        game = self._game_provider()
        candidates = self._candidate_provider()
        candidate = candidates[0] if candidates else None
        fingerprint = _fingerprint(game, candidate)
        scan = live_scan.status()
        self._observe_scan(moment, fingerprint, candidate, scan)

        if scan.get("state") in _ACTIVE_STATES:
            return self._publish(
                str(scan.get("state")),
                str(scan.get("stage") or "扫描进行中"),
                candidate,
                now=moment,
            )
        if not game.running:
            self._next_attempt_at = 0.0
            return self._publish("waiting_game", "等待 Football Manager 27 启动", None, now=moment)
        if candidate is None:
            return self._publish("waiting_save", "未找到 FM27 存档文件", None, now=moment)

        success = (self._persisted.get("last_success") or {}).get("fingerprint")
        if success and success == fingerprint:
            return self._publish("done", "当前游戏与存档已自动同步", candidate, now=moment)

        last_attempt = self._persisted.get("last_attempt") or {}
        if (
            last_attempt.get("fingerprint") == fingerprint
            and last_attempt.get("status") == "failed"
            and not last_attempt.get("retryable")
        ):
            return self._publish(
                "failed",
                str(last_attempt.get("message") or "自动同步失败"),
                candidate,
                now=moment,
            )

        if self._next_attempt_at and moment < self._next_attempt_at:
            return self._publish(
                "retrying",
                f"等待游戏存档载入完成（{int(self._next_attempt_at - moment)} 秒后重试）",
                candidate,
                now=moment,
            )

        save_id, reason = self._save_resolver(candidate)
        if save_id is None:
            return self._publish("awaiting_confirmation", reason, candidate, now=moment)

        outcome = live_scan.start(save_id, trigger="auto")
        if not outcome.get("started"):
            return self._publish("scanning", "已有扫描任务在进行中", candidate, now=moment)
        self._pending = {"fingerprint": fingerprint, "save_id": save_id, "started_at": _now_iso(moment)}
        return self._publish("scanning", "检测到游戏/存档变化，正在自动扫描", candidate, now=moment)

    # ------------------------------------------------------------------ 结果观察
    def _observe_scan(
        self,
        moment: float,
        fingerprint: str,
        candidate: dict[str, Any] | None,
        scan: dict[str, Any],
    ) -> None:
        """把 ``live_scan`` 的完成/失败结果落到状态里，避免重复扫描或无限重试。"""
        state = str(scan.get("state") or "")
        previous = self._observed_scan_state
        self._observed_scan_state = state
        if state == "done" and previous != "done":
            target = (self._pending or {}).get("fingerprint") or fingerprint
            if target:
                self._record_success(target, candidate, scan, moment)
            self._pending = None
        elif state == "failed" and previous != "failed":
            pending = self._pending
            self._pending = None
            if pending is not None:
                self._record_failure(pending["fingerprint"], scan, moment)

    def _record_success(
        self,
        fingerprint: str,
        candidate: dict[str, Any] | None,
        scan: dict[str, Any],
        moment: float,
    ) -> None:
        counts = scan.get("counts") or {}
        with self._lock:
            self._persisted["last_success"] = {
                "fingerprint": fingerprint,
                "save_file": (candidate or {}).get("path"),
                "save_name": (candidate or {}).get("name"),
                "players": counts.get("players"),
                "clubs": counts.get("clubs"),
                "at": _now_iso(moment),
            }
            self._persisted["last_attempt"] = {
                "fingerprint": fingerprint,
                "status": "succeeded",
                "message": None,
                "retryable": False,
                "attempts": self._attempts,
                "at": _now_iso(moment),
            }
            self._attempts = 0
            self._next_attempt_at = 0.0
            payload = dict(self._persisted)
        _write_state(self._path, payload)

    def _record_failure(self, fingerprint: str, scan: dict[str, Any], moment: float) -> None:
        message = str(scan.get("message") or scan.get("stage") or "自动扫描失败")
        retryable = _retryable(message)
        with self._lock:
            self._attempts += 1
            delay = RETRY_DELAYS_SECONDS[min(self._attempts - 1, len(RETRY_DELAYS_SECONDS) - 1)]
            self._next_attempt_at = moment + delay if retryable else 0.0
            self._persisted["last_attempt"] = {
                "fingerprint": fingerprint,
                "status": "failed",
                "message": message,
                "retryable": retryable,
                "attempts": self._attempts,
                "at": _now_iso(moment),
            }
            payload = dict(self._persisted)
        _write_state(self._path, payload)


_runtime: AutoScanRuntime | None = None
_runtime_lock = threading.Lock()


def get_runtime() -> AutoScanRuntime:
    global _runtime
    with _runtime_lock:
        if _runtime is None:
            _runtime = AutoScanRuntime()
        return _runtime


def start() -> bool:
    if not enabled():
        return False
    return get_runtime().start()


def stop() -> None:
    runtime = _runtime
    if runtime is not None:
        runtime.stop()


def status() -> dict[str, Any]:
    runtime = _runtime
    if runtime is None:
        return {
            "enabled": enabled(),
            "running": False,
            "phase": "idle" if enabled() else "disabled",
            "message": "尚未检查" if enabled() else "自动同步未启用",
            "last_success": None,
            "last_attempt": None,
        }
    return runtime.status()


def reset_for_tests() -> None:
    global _runtime
    with _runtime_lock:
        if _runtime is not None:
            _runtime.stop()
        _runtime = None


__all__ = [
    "AutoScanRuntime",
    "ENV_FLAG",
    "INTERVAL_SECONDS",
    "RETRY_DELAYS_SECONDS",
    "enabled",
    "get_runtime",
    "reset_for_tests",
    "start",
    "status",
    "stop",
]
