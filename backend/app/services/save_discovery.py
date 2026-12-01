"""真实 FM27 存档自动发现（V4.5.0）。

设计原则（与任务书一致）：

* **只读**：只读取文件元数据、文件头，可选计算哈希；绝不修改、移动或删除存档。
* **不凭文件名判断身份**：文件名只用于识别滚动备份；是否“当前存档”由可核查证据
  （最后写入时间、文件是否仍被游戏占用、可选的存档内部元数据）给出置信度。
* **不得擅自替换**：当归档目录里存在多个可加载存档且证据不足时，
  ``DiscoveryResult.current`` 保持为 ``None``，只给出 ``most_likely`` 与原因。
* **不依赖 fmsave**：发现阶段默认不解析存档格式；显式开启 ``probe_metadata`` 时才
  以只读方式打开文件读取内部名称/构建号/游戏日期。

本模块不写数据库，也不做安全复制；安全复制与一致性校验见 ``save_snapshot``。
"""

from __future__ import annotations

import ctypes
import hashlib
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

SAVE_EXTENSIONS = {".fm", ".sav"}
SAVE_DIRECTORY_ENVIRONMENT_VARIABLE = "SCOUTMIND_FM_SAVE_DIR"
FM27_FOLDER_NAMES = ("Football Manager 27", "Football Manager 2027")
#: FM27 的可执行文件名在不同发行渠道下可能不同。
GAME_PROCESS_NAMES = frozenset({"fm.exe", "fm", "footballmanager.exe", "football manager 27.exe"})
#: 这些名字是游戏自己的滚动备份，不是可加载的“当前存档”。
ROLLING_BACKUP_MARKERS = ("backup", ".bak")
HEADER_BYTES = 64
DEFAULT_MAX_HASH_BYTES = 512 * 1024 * 1024


def _utc_from_timestamp(value: float) -> datetime:
    return datetime.fromtimestamp(value, tz=timezone.utc)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            block = handle.read(chunk_size)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def _windows_process_names() -> list[str]:
    """列出当前进程名（小写）。非 Windows 返回空列表，调用方据此不猜测。"""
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
    names: list[str] = []
    for line in completed.stdout.splitlines():
        first = line.split(",", 1)[0].strip().strip('"')
        if first:
            names.append(first.lower())
    return names


def _is_locked(path: Path) -> bool | None:
    """只读尝试“独占共享”打开：成功说明没有其他进程持有写句柄。

    这里使用 GENERIC_READ + dwShareMode=0，不申请写权限，因此不会修改文件；
    返回 ``None`` 表示当前平台无法判断（非 Windows）。
    """
    if os.name != "nt":
        return None
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        create_file = kernel32.CreateFileW
        create_file.restype = ctypes.c_void_p
        create_file.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_void_p,
        ]
        close_handle = kernel32.CloseHandle
        close_handle.argtypes = [ctypes.c_void_p]
        generic_read = 0x80000000
        open_existing = 3
        file_attribute_normal = 0x80
        invalid_handle = ctypes.c_void_p(-1).value
        handle = create_file(
            str(path), generic_read, 0, None, open_existing, file_attribute_normal, None
        )
        if handle in (None, invalid_handle):
            # 32/33: sharing violation / lock violation，说明游戏正在占用该文件。
            return ctypes.get_last_error() in (32, 33)
        close_handle(handle)
        return False
    except OSError:
        return None


def is_fm_game_running(process_names: Iterable[str] | None = None) -> bool:
    """是否检测到 FM 游戏进程。仅用于诊断，不作为存档身份证据。"""
    names = set(process_names) if process_names is not None else set(_windows_process_names())
    return bool(names & GAME_PROCESS_NAMES)


def is_rolling_backup(path: Path | str) -> bool:
    """滚动备份（``last save overwrite backup.fm`` 等）不是当前存档候选。"""
    name = Path(path).name.lower()
    return any(marker in name for marker in ROLLING_BACKUP_MARKERS)


@dataclass(frozen=True)
class SaveCandidate:
    """一个被发现的存档文件及可核查证据。"""

    path: Path
    size_bytes: int
    modified_at: datetime
    created_at: datetime | None
    directory_kind: str
    is_rolling_backup: bool
    is_locked: bool | None
    header_hex: str | None
    header_fingerprint: str | None
    content_hash: str | None
    # 以下字段只在 probe_metadata=True 且 fmsave 可用时填充。
    game: str | None = None
    build: str | None = None
    save_name: str | None = None
    game_date: str | None = None
    metadata_status: str = "not_probed"
    metadata_error: str | None = None
    confidence: str = "low"
    reasons: tuple[str, ...] = ()

    @property
    def is_candidate_for_current(self) -> bool:
        return not self.is_rolling_backup

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "file_name": self.path.name,
            "size_bytes": self.size_bytes,
            "modified_at": self.modified_at.isoformat(),
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "directory_kind": self.directory_kind,
            "is_rolling_backup": self.is_rolling_backup,
            "is_locked": self.is_locked,
            "header_hex": self.header_hex,
            "header_fingerprint": self.header_fingerprint,
            "content_hash": self.content_hash,
            "game": self.game,
            "build": self.build,
            "save_name": self.save_name,
            "game_date": self.game_date,
            "metadata_status": self.metadata_status,
            "metadata_error": self.metadata_error,
            "confidence": self.confidence,
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True)
class DiscoveryResult:
    """一次发现的结果。

    ``current`` 只有在证据足以唯一确定时才非空；否则只提供 ``most_likely``，
    调用方必须把身份标记为未验证。
    """

    candidates: tuple[SaveCandidate, ...]
    current: SaveCandidate | None
    most_likely: SaveCandidate | None
    identity_status: str
    confidence: str
    game_running: bool
    scanned_directories: tuple[str, ...]
    reasons: tuple[str, ...]
    discovered_at: datetime

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidates": [item.to_dict() for item in self.candidates],
            "current": self.current.to_dict() if self.current else None,
            "most_likely": self.most_likely.to_dict() if self.most_likely else None,
            "identity_status": self.identity_status,
            "confidence": self.confidence,
            "game_running": self.game_running,
            "scanned_directories": list(self.scanned_directories),
            "reasons": list(self.reasons),
            "discovered_at": self.discovered_at.isoformat(),
        }


@dataclass
class SaveDiscoveryService:
    """在多个已知位置自动发现 FM27 存档。

    ``directories`` 显式给出时只扫描这些目录（便于测试与用户覆盖）；否则按
    环境变量、Documents、OneDrive、Steam Cloud、LocalAppData Cloud、Saved Games
    以及游戏设置文件中的路径依次收集。
    """

    directories: tuple[str | Path, ...] | None = None
    include_content_hash: bool = False
    probe_metadata: bool = False
    max_hash_bytes: int = DEFAULT_MAX_HASH_BYTES
    max_files: int = 200
    _process_names: list[str] | None = field(default=None, repr=False)

    def discover(self) -> DiscoveryResult:
        game_running = is_fm_game_running(self._process_names)
        scanned: list[tuple[Path, str]] = []
        seen: set[str] = set()
        for directory, kind in self._resolve_directories():
            key = str(directory).lower()
            if key in seen:
                continue
            seen.add(key)
            scanned.append((directory, kind))

        candidates: list[SaveCandidate] = []
        for directory, kind in scanned:
            if not directory.is_dir():
                continue
            try:
                entries = list(directory.iterdir())
            except (OSError, PermissionError):
                continue
            for entry in entries:
                if not entry.is_file() or entry.suffix.lower() not in SAVE_EXTENSIONS:
                    continue
                if len(candidates) >= self.max_files:
                    break
                candidate = self._describe(entry, kind)
                if candidate is not None:
                    candidates.append(candidate)

        candidates.sort(key=lambda item: (item.modified_at, item.size_bytes), reverse=True)
        current, most_likely, status, confidence, reasons = self._resolve_identity(candidates)
        return DiscoveryResult(
            candidates=tuple(candidates),
            current=current,
            most_likely=most_likely,
            identity_status=status,
            confidence=confidence,
            game_running=game_running,
            scanned_directories=tuple(str(item[0]) for item in scanned),
            reasons=tuple(reasons),
            discovered_at=datetime.now(timezone.utc),
        )

    # ------------------------------------------------------------------ 内部

    def _describe(self, path: Path, kind: str) -> SaveCandidate | None:
        try:
            stat = path.stat()
        except OSError:
            return None
        if stat.st_size <= 0:
            return None
        modified_at = _utc_from_timestamp(stat.st_mtime)
        created_at = _utc_from_timestamp(stat.st_ctime)
        header_hex, header_fingerprint = self._read_header(path)
        locked = _is_locked(path)
        backup = is_rolling_backup(path)
        content_hash: str | None = None
        reasons: list[str] = [f"来源目录类型：{kind}"]
        if backup:
            reasons.append("文件名含 backup/.bak，按滚动备份处理，不作为当前存档候选")
        if locked:
            reasons.append("文件当前被其他进程占用（只读独占探测失败）")
        if content_hash is None and self.include_content_hash:
            if stat.st_size <= self.max_hash_bytes and not locked:
                try:
                    content_hash = _sha256_file(path)
                    reasons.append("已计算内容哈希")
                except OSError:
                    reasons.append("内容哈希读取失败")
            elif stat.st_size > self.max_hash_bytes:
                reasons.append("文件超过哈希上限，未计算内容哈希")
            else:
                reasons.append("文件正被占用，未计算内容哈希")

        game = build = save_name = game_date = None
        metadata_status = "not_probed"
        metadata_error = None
        if self.probe_metadata:
            metadata = self._probe_metadata(path)
            game = metadata.get("game")
            build = metadata.get("build")
            save_name = metadata.get("save_name")
            game_date = metadata.get("game_date")
            metadata_status = metadata.get("status", "failed")
            metadata_error = metadata.get("error")
            if metadata_status == "ok":
                reasons.append(f"内部元数据可读：{game} {build}，游戏日期 {game_date}")
            elif metadata_error:
                reasons.append(f"内部元数据读取失败：{metadata_error}")

        confidence = "low"
        if backup:
            confidence = "none"
        elif metadata_status == "ok" and game == "FM27":
            confidence = "high" if not locked else "medium"
        elif not locked:
            confidence = "medium"
        else:
            confidence = "low"

        return SaveCandidate(
            path=path,
            size_bytes=stat.st_size,
            modified_at=modified_at,
            created_at=created_at,
            directory_kind=kind,
            is_rolling_backup=backup,
            is_locked=locked,
            header_hex=header_hex,
            header_fingerprint=header_fingerprint,
            content_hash=content_hash,
            game=game,
            build=build,
            save_name=save_name,
            game_date=game_date,
            metadata_status=metadata_status,
            metadata_error=metadata_error,
            confidence=confidence,
            reasons=tuple(reasons),
        )

    @staticmethod
    def _read_header(path: Path) -> tuple[str | None, str | None]:
        try:
            with path.open("rb") as handle:
                data = handle.read(HEADER_BYTES)
        except OSError:
            return None, None
        return data.hex(), _sha256_bytes(data)

    @staticmethod
    def _probe_metadata(path: Path) -> dict[str, Any]:
        """只读打开存档读取内部元数据；失败不抛异常，由调用方记录原因。"""
        try:
            import fmsave  # 可选依赖：未安装时发现功能仍然可用。
        except ImportError:
            return {"status": "unavailable", "error": "fmsave 未安装"}
        try:
            save = fmsave.open(str(path), strict=False)
        except Exception as exc:  # noqa: BLE001 - 第三方异常类型随版本变化
            return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
        try:
            info = save.info
            return {
                "status": "ok",
                "game": getattr(info, "game", None),
                "build": getattr(info, "build", None),
                "save_name": getattr(info, "save_name", None),
                "game_date": str(getattr(info, "game_date", None)),
            }
        finally:
            try:
                save.close()
            except Exception:  # noqa: BLE001
                pass

    def _resolve_directories(self) -> list[tuple[Path, str]]:
        if self.directories:
            return [(Path(item), "explicit") for item in self.directories]
        configured = os.environ.get(SAVE_DIRECTORY_ENVIRONMENT_VARIABLE, "")
        if configured.strip():
            return [
                (Path(item), "environment_override")
                for item in configured.split(";")
                if item.strip()
            ]

        resolved: list[tuple[Path, str]] = []
        documents_roots: list[Path] = []
        home = Path.home()
        user_profile = Path(os.environ.get("USERPROFILE", str(home)))
        for base in (home / "Documents", user_profile / "Documents"):
            documents_roots.append(base)
        onedrive = os.environ.get("OneDrive", "")
        if onedrive:
            documents_roots.append(Path(onedrive) / "Documents")
        try:
            documents_roots.extend(
                path / "Documents" for path in home.glob("OneDrive*") if path.is_dir()
            )
        except OSError:
            pass

        for documents in self._dedupe_paths(documents_roots):
            for folder in FM27_FOLDER_NAMES:
                resolved.append((documents / "Sports Interactive" / folder / "games", "documents"))

        for folder in FM27_FOLDER_NAMES:
            local = os.environ.get("LOCALAPPDATA", "")
            if local:
                resolved.append(
                    (Path(local) / "Sports Interactive" / folder / "cloud" / "games", "steam_cloud")
                )
            resolved.append(
                (
                    Path(os.environ.get("USERPROFILE", str(home)))
                    / "Saved Games"
                    / "Sports Interactive"
                    / folder
                    / "games",
                    "saved_games",
                )
            )

        resolved.extend((path, "steam_cloud") for path in self._steam_cloud_directories())
        resolved.extend(
            (path, "game_settings") for path in self._directories_from_game_settings()
        )
        return self._dedupe_paths_with_kind(resolved)

    @staticmethod
    def _dedupe_paths(paths: Iterable[Path]) -> list[Path]:
        seen: set[str] = set()
        result: list[Path] = []
        for path in paths:
            key = str(path).lower()
            if key not in seen:
                seen.add(key)
                result.append(path)
        return result

    @staticmethod
    def _dedupe_paths_with_kind(items: Iterable[tuple[Path, str]]) -> list[tuple[Path, str]]:
        seen: set[str] = set()
        result: list[tuple[Path, str]] = []
        for path, kind in items:
            key = str(path).lower()
            if key not in seen:
                seen.add(key)
                result.append((path, kind))
        return result

    @staticmethod
    def _steam_cloud_directories() -> list[Path]:
        roots: list[Path] = []
        for variable in ("PROGRAMFILES(X86)", "PROGRAMFILES"):
            base = os.environ.get(variable)
            if base:
                roots.append(Path(base) / "Steam" / "userdata")
        result: list[Path] = []
        for root in roots:
            if not root.is_dir():
                continue
            try:
                user_dirs = [item for item in root.iterdir() if item.is_dir()]
            except OSError:
                continue
            for user_dir in user_dirs:
                try:
                    app_dirs = [item for item in user_dir.iterdir() if item.is_dir()]
                except OSError:
                    continue
                for app_dir in app_dirs:
                    remote = app_dir / "remote"
                    if not remote.is_dir():
                        continue
                    try:
                        if any(remote.glob("*.fm")):
                            result.append(remote)
                        for child in remote.iterdir():
                            if child.is_dir() and child.name.lower() == "games":
                                result.append(child)
                    except OSError:
                        continue
        return result

    @staticmethod
    def _directories_from_game_settings() -> list[Path]:
        """从游戏设置 XML 中查找用户自定义存档目录。

        只读取 ``%LOCALAPPDATA%/Sports Interactive/<FM27>`` 下的小型 XML 文件；
        找不到就返回空列表，绝不猜测。
        """
        local = os.environ.get("LOCALAPPDATA", "")
        if not local:
            return []
        result: list[Path] = []
        pattern = re.compile(r'(?:save[_-]?path|save[_-]?dir|saves)[^>]*value="([^"]+)"', re.IGNORECASE)
        for folder in FM27_FOLDER_NAMES:
            base = Path(local) / "Sports Interactive" / folder
            if not base.is_dir():
                continue
            try:
                xml_files = [
                    item
                    for item in base.rglob("*.xml")
                    if item.is_file() and item.stat().st_size <= 1024 * 1024
                ]
            except OSError:
                continue
            for xml_file in xml_files[:80]:
                try:
                    text = xml_file.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                for match in pattern.finditer(text):
                    raw = match.group(1).replace("/", "\\")
                    candidate = Path(raw)
                    if candidate.is_dir():
                        result.append(candidate)
        return result

    @staticmethod
    def _resolve_identity(
        candidates: list[SaveCandidate],
    ) -> tuple[SaveCandidate | None, SaveCandidate | None, str, str, list[str]]:
        loadable = [item for item in candidates if item.is_candidate_for_current]
        if not loadable:
            return None, None, "no_candidate", "none", ["没有发现可加载的 .fm/.sav 存档"]

        reasons: list[str] = []
        most_likely = loadable[0]
        if len(loadable) == 1:
            only = loadable[0]
            return only, only, "unique_candidate", only.confidence, ["只有一个可加载存档候选"]

        reasons.append(f"发现 {len(loadable)} 个可加载存档，无法仅凭文件证据唯一确定当前存档")
        locked = [item for item in loadable if item.is_locked]
        if len(locked) == 1:
            reasons.append(
                f"仅 {locked[0].path.name} 当前被游戏占用；这只是辅助信号，不构成身份验证"
            )
        newest, second = loadable[0], loadable[1]
        delta = (newest.modified_at - second.modified_at).total_seconds()
        if delta >= 60:
            reasons.append(
                f"{newest.path.name} 比第二新的存档晚 {delta:.0f} 秒写入，作为“最可能”候选"
            )
        else:
            reasons.append("最新两个存档的写入时间差不足 60 秒，排序证据不足")
        return None, most_likely, "ambiguous", "low", reasons


def discover_saves(
    *,
    directories: Iterable[str | Path] | None = None,
    include_content_hash: bool = False,
    probe_metadata: bool = False,
) -> DiscoveryResult:
    """便捷入口；行为与 :class:`SaveDiscoveryService` 一致。"""
    return SaveDiscoveryService(
        directories=tuple(directories) if directories is not None else None,
        include_content_hash=include_content_hash,
        probe_metadata=probe_metadata,
    ).discover()


__all__ = [
    "DiscoveryResult",
    "SAVE_DIRECTORY_ENVIRONMENT_VARIABLE",
    "SaveCandidate",
    "SaveDiscoveryService",
    "discover_saves",
    "is_fm_game_running",
    "is_rolling_backup",
]
