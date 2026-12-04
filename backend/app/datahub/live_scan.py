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

from sqlalchemy import select

from ..config import settings
from ..db import SessionLocal
from ..models import Club, FmSave, SaveIdentity
from ..schemas import SaveEvidenceIn, SaveIdentityRegisterIn, SaveIdentityVerifyIn
from ..services import save_identity as identities
from .engine import AutomaticDataImportEngine

SCAN_TIMEOUT_SECONDS = 900
_ACTIVE_STATES = {"starting", "scanning", "importing"}
_DUMP_ROOT = Path(tempfile.gettempdir()) / "scoutmind" / "fmreader"
_DUMP_PATH_PATTERN = re.compile(r"([A-Za-z]:\\[^\r\n\"]*?fmreader\\[^\r\n\".]+)")

_lock = threading.Lock()
_state: dict[str, Any] = {}

# 与 backend/app/services/build_compatibility.py 的 OVERLAY_ENV 保持一致：
# validate-build 写入的自动验证结论必须被后续 scan 进程读到，否则会出现“验证通过但仍拒绝扫描”。
COMPAT_OVERLAY_ENV = "SCOUTMIND_COMPAT_OVERLAY"


def _reader_environment() -> dict[str, str]:
    env = dict(os.environ)
    env.setdefault(COMPAT_OVERLAY_ENV, str(settings.data_dir / "compatibility-overlay.json"))
    return env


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
        "save_file": None,
        "identity_status": None,
        "identity_fingerprint": None,
        "trigger": None,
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


def save_directories() -> list[Path]:
    """FM27 可能使用的存档目录（含 OneDrive 重定向与 2027 别名）。"""
    home = Path.home()
    names = ("Football Manager 27", "Football Manager 2027")
    roots = (home / "Documents" / "Sports Interactive", home / "OneDrive" / "Documents" / "Sports Interactive")
    found: list[Path] = []
    for root in roots:
        for name in names:
            candidate = root / name / "games"
            try:
                if candidate.is_dir() and candidate.resolve() not in {item.resolve() for item in found}:
                    found.append(candidate)
            except OSError:
                continue
    return found


def list_save_files() -> list[dict[str, Any]]:
    """列出候选存档文件（按修改时间倒序），供用户确认当前存档。"""
    items: list[dict[str, Any]] = []
    for directory in save_directories():
        try:
            files = list(directory.glob("*.fm"))
        except OSError:
            continue
        for path in files:
            try:
                stat = path.stat()
            except OSError:
                continue
            items.append(
                {
                    "name": path.name,
                    "path": str(path),
                    "size": stat.st_size,
                    "modified_at": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
                }
            )
    items.sort(key=lambda item: item["modified_at"], reverse=True)
    return items


def resolve_save_file(chosen: str) -> Path:
    """校验用户选择的存档文件确实位于 FM27 存档目录，且为 .fm 文件。"""
    path = Path(chosen).expanduser()
    if path.suffix.lower() != ".fm":
        raise LiveScanError("请选择 .fm 存档文件")
    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        raise LiveScanError("选择的存档文件不存在") from exc
    allowed = {directory.resolve() for directory in save_directories()}
    if resolved.parent not in allowed:
        raise LiveScanError("选择的文件不在 FM27 存档目录中")
    return resolved


def is_running() -> bool:
    with _lock:
        return _state["state"] in _ACTIVE_STATES


def start(save_id: int, save_file: str | None = None, *, trigger: str = "manual") -> dict[str, Any]:
    """启动后台扫描；已有任务时返回运行中的任务而不重复启动。

    ``trigger``：``manual``（用户点击同步）或 ``auto``（后台监督器自动触发）。
    自动触发会先做“本队一致性”保护，避免把另一份存档的数据并入当前存档。
    """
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
                "save_file": save_file,
                "started_at": datetime.now(timezone.utc).isoformat(),
                "trigger": trigger,
            }
        )
    thread = threading.Thread(target=_run, args=(save_id, save_file, trigger), daemon=True, name="scoutmind-live-scan")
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


def _reader_identity(reader: Path, save_file: str | None) -> dict[str, Any] | None:
    """读取器对“当前存档是谁”的判断与证据；读取器可能以退出码 3 表示只能到 candidate。"""
    command = [str(reader), "save-identity", "--json"]
    if save_file:
        command.extend(["--save-file", save_file])
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            timeout=120,
            creationflags=0x08000000 if os.name == "nt" else 0,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return _last_json(_decode(completed.stdout))


def _ensure_identity(session, save: FmSave, reader: Path, save_file: str | None) -> int | None:
    """已有 verified 身份则复用；用户在同步时显式选择存档文件则登记并人工确认。"""
    verified = session.scalar(
        select(SaveIdentity)
        .where(SaveIdentity.fm_save_id == save.id, SaveIdentity.identity_status == "verified")
        .order_by(SaveIdentity.id.desc())
    )
    if verified is not None:
        return verified.id
    if not save_file:
        return None

    payload = _reader_identity(reader, save_file)
    if not payload:
        raise LiveScanError("读取器没有返回存档身份信息")
    info = payload.get("identity") or {}
    fingerprint = str(info.get("fingerprint") or "")
    if not fingerprint.startswith("si:v1:") or info.get("kind") == "unresolved":
        raise LiveScanError("读取器无法为该存档建立身份，请确认文件确实属于当前 FM27 存档")
    evidence = [
        SaveEvidenceIn(
            type=str(item.get("type") or "").lower(),
            source=str(item.get("source") or "file"),
            hash=str(item.get("hash") or ""),
            version=str(item["version"]) if item.get("version") is not None else None,
            confidence=str(item.get("confidence") or "none"),
            detail=item.get("detail"),
        )
        for item in payload.get("evidence") or []
        if str(item.get("type", "")).lower() in {"save_file_metadata", "save_file_hash", "save_file_header"}
        and item.get("hash")
    ]
    if not evidence:
        raise LiveScanError("读取器没有提供可登记的存档文件证据")
    session_info = payload.get("session") or {}
    request = SaveIdentityRegisterIn(
        save_id=save.id,
        fingerprint=fingerprint,
        fingerprint_version=int(info.get("version") or 1),
        identity_status=str(payload.get("status") or "candidate"),
        confidence=str(info.get("confidence") or "low"),
        kind=str(info.get("kind") or "save_file"),
        game_build=session_info.get("game_build"),
        plugin_version=session_info.get("plugin_version"),
        ambiguous=bool(payload.get("ambiguous")),
        evidence=evidence,
        agent_id="desktop",
        session_key=session_info.get("session_key"),
    )
    row = identities.register_identity(session, save, request, actor="desktop")
    session.flush()
    identities.verify_identity(
        session,
        save,
        row.id,
        SaveIdentityVerifyIn(
            confirmed_fingerprint=row.identity_fingerprint,
            basis=f"用户在同步时选择当前存档：{Path(save_file).name}",
            actor="user",
        ),
    )
    # V4.5.7：把读取器检测到的真实构建号同步到存档，MyClubContext 才能展示兼容性状态。
    detected_build = str(session_info.get("game_build") or "").strip()
    if detected_build and save.game_build != detected_build:
        save.game_build = detected_build
        session.flush()
    session.commit()
    return row.id


def _dump_user_club(dump: Path) -> str | None:
    """只读读取 dump 头部的 ``meta.myClub``；缺失时返回 ``None``，绝不猜测。"""
    try:
        with dump.open("rb") as handle:
            head = handle.read(65536)
    except OSError:
        return None
    match = re.search(rb'"myClub"\s*:\s*"([^"]*)"', head)
    if not match:
        return None
    name = _decode(match.group(1)).strip()
    return name or None


def _clubs_equivalent(left: str, right: str) -> bool:
    first = "".join(left.split()).lower()
    second = "".join(right.split()).lower()
    if not first or not second:
        return True
    return first == second or first in second or second in first


def _guard_auto_import(dump: Path, save_id: int) -> None:
    """自动扫描的存档隔离保护：本队不一致时拒绝导入。

    读取器有时不提供 ``meta.myClub``（例如本次扫描未解析到本队），此时没有可比较的
    证据，保持原有行为；一旦提供了本队且与当前存档不同，说明用户可能载入了另一份存档，
    必须停下来让用户确认，绝不能把另一份存档的球员并入当前存档。
    """
    club_name = _dump_user_club(dump)
    if not club_name:
        return
    session = SessionLocal()
    try:
        save = session.get(FmSave, save_id)
        if save is None or save.user_club_id is None:
            return
        club = session.get(Club, save.user_club_id)
        if club is None or not club.name:
            return
        if not _clubs_equivalent(club.name, club_name):
            raise LiveScanError(
                f"检测到的存档本队为「{club_name}」，与当前存档「{club.name}」不一致："
                "已跳过自动导入。请切换到正确存档，或手动点击「同步游戏数据」确认。"
            )
    finally:
        session.close()


def _run(save_id: int, save_file: str | None = None, trigger: str = "manual") -> None:
    try:
        reader = reader_executable()
        if reader is None:
            raise LiveScanError("未找到本机读取器 ScoutMind.LiveReader.exe，请重新安装完整安装包")

        identity_id: int | None = None
        if save_file:
            _set(stage="正在确认当前存档")
            identity_session = SessionLocal()
            try:
                save = identity_session.get(FmSave, save_id)
                if save is None:
                    raise LiveScanError("当前存档不存在")
                identity_id = _ensure_identity(identity_session, save, reader, save_file)
                row = identity_session.get(SaveIdentity, identity_id) if identity_id else None
                _set(
                    identity_status=row.identity_status if row is not None else None,
                    identity_fingerprint=row.identity_fingerprint if row is not None else None,
                )
            except LiveScanError:
                raise
            except Exception as exc:  # noqa: BLE001 - 身份失败不应阻断扫描，但必须告知
                _set(message=f"存档身份确认失败，本次按未验证存档写入：{exc}")
            finally:
                identity_session.close()

        _set(state="scanning", stage="正在扫描游戏内存")
        began = time.time()
        try:
            completed = subprocess.run(
                [str(reader), "scan", "--output", str(_DUMP_ROOT), "--json"],
                capture_output=True,
                timeout=SCAN_TIMEOUT_SECONDS,
                env=_reader_environment(),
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
        if trigger == "auto":
            _guard_auto_import(dump, save_id)
        _set(state="importing", stage="正在导入数据（首次全量约 15–40 分钟）", dump_path=str(dump))

        session = SessionLocal()
        try:
            report = AutomaticDataImportEngine(session).run(
                save_id, dump.read_bytes(), filename=dump.name, identity_id=identity_id
            )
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
