"""运行时内存能力探测（只读、无偏移注入）。

结论必须是真实的：当前没有取得 FM27 27.1.0+2505117 交易对象的
**经真实样本验证** 的内存布局，因此本模块不提供任何内存偏移，
并明确返回 ``BLOCKED``。这样可以避免把猜测偏移用于生产读取。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class MemoryTransferProfile:
    """已验证的内存结构定义。当前为空：没有可安全使用的偏移。"""

    build: str
    object_name: str
    offsets: dict[str, int]
    verified_rows: int
    evidence: str


#: 实测登记表（空）。没有真实验证就不登记，防止误用固定偏移。
MEMORY_PROFILES: dict[str, MemoryTransferProfile] = {}


def _process_lister():  # 延迟导入，避免无 psutil 环境导入失败
    try:
        from ..passive_transfer.identity import find_game_processes
    except Exception:  # noqa: BLE001
        return lambda: []
    return find_game_processes


def inspect_runtime_memory(build: str | None = None) -> dict[str, object]:
    """返回只读内存能力报告；绝不修改进程、绝不注入。"""

    try:
        processes = _process_lister()()
    except Exception as exc:  # noqa: BLE001
        processes = []
        process_error = f"{type(exc).__name__}: {exc}"
    else:
        process_error = None

    profile = MEMORY_PROFILES.get(build or "")
    return {
        "game_running": bool(processes),
        "processes": processes,
        "process_error": process_error,
        "build": build,
        "capability": "AVAILABLE" if profile else "BLOCKED",
        "reason": (
            None
            if profile
            else "未取得该 build 交易对象的真实验证内存布局；不提供偏移，"
            "运行时交易读取保持关闭，等待独立取证。"
        ),
        "verified_offsets": dict(profile.offsets) if profile else {},
        "verified_rows": profile.verified_rows if profile else 0,
        "evidence": profile.evidence if profile else None,
        "read_only": True,
        "injection": False,
        "memory_write": False,
    }
