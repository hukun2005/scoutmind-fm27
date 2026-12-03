"""V4.5.3 进程与身份探测（只读，不触碰游戏内存）。

严格区分五层身份（任务书要求）：

* ``FileIdentity``：文件大小 / 修改时间 / 头部指纹 / 内容哈希；
* ``SaveIdentity``：存档内部名称 / 构建 / 游戏日期；
* ``RuntimeSessionIdentity``：当前游戏进程与会话；
* ``ManagerCareerIdentity``：经理任职上下文；
* ``ActiveClubIdentity``：当前执教俱乐部。

本模块只提供**可核查的证据**；无法确认时返回 ``AMBIGUOUS``，绝不猜测。
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import time
from dataclasses import dataclass
from typing import Any

GAME_PROCESS_NAMES = ("fm.exe", "footballmanager.exe", "football manager 27.exe")
QUERY_LIMITED_INFORMATION = 0x1000


@dataclass(frozen=True)
class ProcessSample:
    pid: int
    cpu_seconds: float | None
    working_set_mb: float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "pid": self.pid,
            "cpu_seconds": self.cpu_seconds,
            "working_set_mb": self.working_set_mb,
        }


def find_game_processes() -> list[dict[str, Any]]:
    """用 ``tasklist`` 列出可能的 FM27 进程（只读，不注入）。"""
    if os.name != "nt":
        return []
    try:
        completed = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return []
    found: list[dict[str, Any]] = []
    for line in completed.stdout.splitlines():
        parts = [part.strip().strip('"') for part in line.split('","')]
        if len(parts) < 2:
            continue
        name = parts[0].strip('"').lower()
        if name in GAME_PROCESS_NAMES or name == "fm27.exe":
            pid_text = parts[1].strip('"')
            if pid_text.isdigit():
                found.append({"name": name, "pid": int(pid_text)})
    return found


class _ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong),
        ("PageFaultCount", ctypes.c_ulong),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def _filetime_to_seconds(value: int) -> float:
    return value / 10_000_000.0


def sample_process(pid: int) -> ProcessSample | None:
    """读取进程 CPU 累计时间与工作集大小。

    只请求 ``PROCESS_QUERY_LIMITED_INFORMATION``，不读游戏内存、不修改进程。
    """
    if os.name != "nt":
        return None
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return None
    try:
        creation = ctypes.c_ulonglong()
        exit_time = ctypes.c_ulonglong()
        kernel = ctypes.c_ulonglong()
        user = ctypes.c_ulonglong()
        ok = kernel32.GetProcessTimes(
            handle,
            ctypes.byref(creation),
            ctypes.byref(exit_time),
            ctypes.byref(kernel),
            ctypes.byref(user),
        )
        cpu_seconds = None
        if ok:
            cpu_seconds = _filetime_to_seconds(kernel.value) + _filetime_to_seconds(user.value)
        counters = _ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        working_set_mb = None
        psapi = ctypes.windll.psapi
        if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            working_set_mb = round(counters.WorkingSetSize / (1024 * 1024), 1)
        return ProcessSample(pid=int(pid), cpu_seconds=cpu_seconds, working_set_mb=working_set_mb)
    finally:
        kernel32.CloseHandle(handle)


class CpuRateTracker:
    """用两次采样计算游戏 CPU 占用率（0-100），用于自适应降频。"""

    def __init__(self) -> None:
        self._last: tuple[int, float, float] | None = None

    def rate(self, pid: int) -> float | None:
        sample = sample_process(pid)
        if sample is None or sample.cpu_seconds is None:
            return None
        now = time.monotonic()
        if self._last is None or self._last[0] != pid:
            self._last = (pid, sample.cpu_seconds, now)
            return None
        last_pid, last_cpu, last_time = self._last
        elapsed = max(0.001, now - last_time)
        self._last = (pid, sample.cpu_seconds, now)
        delta = max(0.0, sample.cpu_seconds - last_cpu)
        # 多核机器上单进程最大可到 100%；超过 100 视为多线程满载。
        return round(min(100.0, delta / elapsed * 100.0), 1)


def file_fingerprint(path: str, size_bytes: int, modified_at: float) -> str:
    """文件版本键：只用于判断“文件是否变化”，不能当作存档逻辑身份。

    使用微秒精度而不是整秒：同一秒内两次保存且大小相同的情况虽然罕见，
    但秒级精度可能导致误判“未变化”而漏读存档。
    """
    import hashlib

    basis = (
        f"{os.path.normcase(path)}|{size_bytes}|{int(round(modified_at * 1_000_000))}"
    )
    return "fk:v2:" + hashlib.sha256(basis.encode("utf-8")).hexdigest()[:32]
