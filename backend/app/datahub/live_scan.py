"""一键扫描：由后端调用本机读取器，扫描完成后自动导入。

桌面端「同步游戏数据」不再只是连接检查：这里启动 ``ScoutMind.LiveReader.exe scan``，
读取器成功后在 ``%TEMP%\\scoutmind\\fmreader\\<时间戳>\\dump.json`` 写入 FMSuperScout 导出，
再用与 ``POST /data-hub/import`` 完全相同的引擎导入。

任务在后台线程运行（一次全量导入约 15–40 分钟），前端轮询状态，不阻塞 API。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..config import settings
from ..db import SessionLocal
from .engine import AutomaticDataImportEngine

SCAN_TIMEOUT_SECONDS = 900
_ACTIVE_STATES = {"starting", "scanning", "importing"}
_DUMP_ROOT = Path(tempfile.gettempdir()) / "scoutmind" / "fmreader"
_DUMP_PATH_PATTERN = re.compile(r"([A-Za-z]:\\[^\r\n\"]*?fmreader\\[^\r\n\".]+)")

_lock = threading.Lock()
_state: dict[str, Any] = {}


class LiveScanError(RuntimeError):
    """一键扫描失败；消息直接展示给用户。"""


def _blank_state() -> dict[str, Any]:
    return {
        "state": "idle",
        "stage": "空闲",
        "message": None,
        "save_id": None,
        "started_at": None,
        "finished_at": None,
        "status": None,
        "counts": None,
        "dump_path": None,
    }


_state.update(_blank_state())


def reader_executable() -> Path | None:
    """按“显式配置 → 打包布局 → 仓库布局”的顺序定位读取器。"""
    candidates: list[Path] = []
    if settings.reader_path:
        candidates.append(Path(settings.reader_path))
    # 打包形态：resources/backend/ScoutMindFM27.exe → resources/live-reader/ScoutMind.LiveReader.exe
    candidates.append(
        Path(sys.executable).resolve().parent.parent / "live-reader" / "ScoutMind.LiveReader.exe"
    )
    repo = Path(__file__).resolve().parents[3]
    candidates.extend(
        [
            repo / "release-assets" / "live-reader" / "ScoutMind.LiveReader.exe",
            repo / "publish" / "win-x64" / "ScoutMind.LiveReader.exe",
            repo / "live-reader" / "publish" / "win-x64" / "ScoutMind.LiveReader.exe",
        ]
    )
    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def status() -> dict[str, Any]:
    """当前任务快照；运行中补充已耗时。"""
    with _lock:
        snapshot = dict(_state)
    started = snapshot.get("started_at")
    if started and snapshot["state"] in _ACTIVE_STATES:
        try:
            began = datetime.fromisoformat(str(started))
            snapshot["elapsed_seconds"] = round((datetime.now(timezone.utc) - began).total_seconds(), 1)
        except ValueError:
            snapshot["elapsed_seconds"] = None
    return snapshot


def is_running() -> bool:
    with _lock:
        return _state["state"] in _ACTIVE_STATES


def start(save_id: int) -> dict[str, Any]:
    """启动后台扫描；已有任务时返回运行中的任务而不重复启动。"""
    with _lock:
        if _state["state"] in _ACTIVE_STATES:
            return {"started": False, "job": dict(_state)}
        _state.clear()
        _state.update(_blank_state())
        _state.update(
            {
                "state": "starting",
                "stage": "正在启动读取器",
                "save_id": save_id,
                "started_at": datetime.now(timezone.utc).isoformat(),
            }
        )
    thread = threading.Thread(target=_run, args=(save_id,), daemon=True, name="scoutmind-live-scan")
    thread.start()
    return {"started": True, "job": status()}


def _set(**fields: Any) -> None:
    with _lock:
        _state.update(fields)


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _last_json(text: str) -> dict[str, Any] | None:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        payload = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _failure_message(returncode: int, payload: dict[str, Any] | None, stderr: str) -> str:
    reason = ""
    if payload:
        reason = str(payload.get("failureReason") or payload.get("output") or "").strip()
    if not reason:
        reason = stderr.strip()
    if returncode == 2:
        return "未检测到正在运行的 FM27：请先启动游戏并进入存档"
    if returncode == 3:
        return "当前 FM27 构建不在已验证列表中，读取器拒绝扫描"
    if returncode == 4 or "probe" in reason.lower() or "探测" in reason:
        return "游戏存档尚未完全载入：请进入存档并等待世界加载完成后再扫描（读取器要求至少 20 名可识别球员）"
    return reason or f"读取器扫描失败（退出码 {returncode}）"


def _dump_from_output(text: str) -> Path | None:
    match = _DUMP_PATH_PATTERN.search(text)
    if not match:
        return None
    candidate = Path(match.group(1).strip().rstrip("."))
    dump = candidate / "dump.json"
    return dump if dump.is_file() else None


def _find_dump(since: float) -> Path | None:
    """读取器把 dump 写到 ``%TEMP%\\scoutmind\\fmreader\\<时间戳>``；取本次运行后最新的一份。"""
    try:
        folders = [item for item in _DUMP_ROOT.iterdir() if item.is_dir()]
    except OSError:
        return None
    newest: tuple[float, Path] | None = None
    for folder in folders:
        dump = folder / "dump.json"
        try:
            modified = dump.stat().st_mtime
        except OSError:
            continue
        if modified + 5 < since or not dump.is_file():
            continue
        if newest is None or modified > newest[0]:
            newest = (modified, dump)
    return newest[1] if newest else None


def _run(save_id: int) -> None:
    try:
        reader = reader_executable()
        if reader is None:
            raise LiveScanError("未找到本机读取器 ScoutMind.LiveReader.exe，请重新安装完整安装包")
        _set(state="scanning", stage="正在扫描游戏内存")
        began = time.time()
        try:
            completed = subprocess.run(
                [str(reader), "scan", "--output", str(_DUMP_ROOT), "--json"],
                capture_output=True,
                timeout=SCAN_TIMEOUT_SECONDS,
                creationflags=0x08000000 if os.name == "nt" else 0,
            )
        except subprocess.TimeoutExpired as exc:
            raise LiveScanError(f"读取器扫描超过 {SCAN_TIMEOUT_SECONDS} 秒未完成") from exc
        stdout = _decode(completed.stdout)
        payload = _last_json(stdout)
        if completed.returncode != 0:
            raise LiveScanError(_failure_message(completed.returncode, payload, _decode(completed.stderr)))

        dump = _dump_from_output(stdout) or _find_dump(began)
        if dump is None:
            raise LiveScanError("扫描已完成，但没有找到可导入的 dump.json")
        _set(state="importing", stage="正在导入数据（首次全量约 15–40 分钟）", dump_path=str(dump))

        session = SessionLocal()
        try:
            report = AutomaticDataImportEngine(session).run(save_id, dump.read_bytes(), filename=dump.name)
        finally:
            session.close()
        body = report.payload()
        if report.status == "BLOCKED":
            message = (body.get("detection") or {}).get("message") or "扫描数据无法导入"
            raise LiveScanError(str(message))
        counts = body.get("counts") or {}
        _set(
            state="done",
            stage="扫描与导入完成",
            status=report.status,
            counts=counts,
            message=None,
            finished_at=datetime.now(timezone.utc).isoformat(),
        )
    except LiveScanError as exc:
        _set(state="failed", stage="扫描失败", message=str(exc), finished_at=datetime.now(timezone.utc).isoformat())
    except Exception as exc:  # noqa: BLE001 - 后台线程必须把失败回传给前端
        _set(
            state="failed",
            stage="扫描失败",
            message=f"扫描或导入失败：{exc}",
            finished_at=datetime.now(timezone.utc).isoformat(),
        )


def reset_for_tests() -> None:
    """测试用：清空任务状态。"""
    with _lock:
        _state.clear()
        _state.update(_blank_state())
