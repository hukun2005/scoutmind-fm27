"""FM27 中文名称补丁（爆棚）检测与真实解析（V6.6）。

设计边界（任务书 §6）：

* 只读扫描用户已经安装的 FM27 数据库目录，绝不修改游戏文件或补丁；
* 以 SHA-256 做增量扫描，同一个文件内容不变就不再解析；
* 解析结果为游戏自身提供的中文名，不做机器翻译、不猜测；
* 无法解析的二进制文件（``.dbc`` / ``.dat``）如实记录大小、哈希与失败原因。

俱乐部名映射按 LNC 里的俱乐部 UID 精确匹配 ``clubs.uid``；球员名优先按 LNC 的
``Person Unique ID`` 匹配 ``player_instances.game_unique_id``，其次使用仓库内由 FM27
官方 ``lang_db.dat`` 构建的只读词典。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Club, Player, PlayerInstance
from .player_name_zh import dictionary

_TEXT_SUFFIXES = {".lnc", ".txt", ".edt", ".ddt"}
_BINARY_SUFFIXES = {".dbc", ".dat", ".fmb", ".fmf"}
_CLUB_LONG = re.compile(r'^"CLUB_LONG_NAME_CHANGE"\s+(\d+)\s+"([^"]*)"')
_CLUB_SHORT = re.compile(r'^"CLUB_SHORT_NAME_CHANGE"\s+(\d+)\s+"([^"]*)"')
_PLAYER = re.compile(r'^"CHANGE_PLAYER_NAME"\s+(\d+)\s+"([^"]*)"\s+"([^"]*)"\s+"([^"]*)"')
_COMP_LONG = re.compile(r'^"COMP_LONG_NAME_CHANGE"\s+(\d+)\s+"([^"]*)"')

_CACHE_NAME = "fm_name_patch_cache.json"


@dataclass
class FileResult:
    path: str
    suffix: str
    size: int
    sha256: str
    kind: str
    parsed: bool
    clubs: int = 0
    players: int = 0
    competitions: int = 0
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "suffix": self.suffix,
            "size": self.size,
            "sha256": self.sha256,
            "kind": self.kind,
            "parsed": self.parsed,
            "clubs": self.clubs,
            "players": self.players,
            "competitions": self.competitions,
            "error": self.error,
        }


@dataclass
class ScanResult:
    database_root: str | None = None
    install_dir: str | None = None
    versions: list[str] = field(default_factory=list)
    selected_version: str | None = None
    database_xml: str | None = None
    patch_detected: bool = False
    scanned_at: str | None = None
    files: list[FileResult] = field(default_factory=list)
    club_names: dict[str, str] = field(default_factory=dict)
    club_short_names: dict[str, str] = field(default_factory=dict)
    player_names: dict[str, str] = field(default_factory=dict)
    used_cache: bool = False
    errors: list[str] = field(default_factory=list)
    lang_db: dict[str, Any] = field(default_factory=dict)

    def summary(self) -> dict[str, Any]:
        parsed = [item for item in self.files if item.parsed]
        failed = [item for item in self.files if not item.parsed]
        return {
            "database_root": self.database_root,
            "install_dir": self.install_dir,
            "versions": self.versions,
            "selected_version": self.selected_version,
            "database_xml": self.database_xml,
            "patch_detected": self.patch_detected,
            "scanned_at": self.scanned_at,
            "file_count": len(self.files),
            "parsed_files": len(parsed),
            "failed_files": len(failed),
            "club_names": len(self.club_names),
            "club_short_names": len(self.club_short_names),
            "player_names": len(self.player_names),
            "used_cache": self.used_cache,
            "errors": self.errors,
            "lang_db": self.lang_db,
            "failed_details": [item.to_dict() for item in failed],
        }


def _cache_path() -> Path:
    return Path(settings.data_dir) / _CACHE_NAME


def _load_cache() -> dict[str, Any]:
    path = _cache_path()
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_cache(payload: dict[str, Any]) -> None:
    path = _cache_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _decode(raw: bytes) -> str:
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16")
    for encoding in ("utf-8-sig", "utf-8", "gbk", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


def _steam_libraries() -> list[Path]:
    """从 Steam 注册表与 libraryfolders.vdf 找出所有库目录。"""
    roots: list[Path] = []
    steam_path: Path | None = None
    try:
        import winreg  # type: ignore[import-not-found]

        for hive, key in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
        ):
            try:
                with winreg.OpenKey(hive, key) as handle:
                    value, _ = winreg.QueryValueEx(handle, "SteamPath")
                    steam_path = Path(str(value))
                    break
            except OSError:
                continue
    except ImportError:
        steam_path = None
    if steam_path is None:
        for candidate in (Path(r"C:\Program Files (x86)\Steam"), Path(r"C:\Program Files\Steam"), Path(r"D:\steam")):
            if candidate.is_dir():
                steam_path = candidate
                break
    if steam_path is None:
        return roots
    roots.append(steam_path)
    vdf = steam_path / "steamapps" / "libraryfolders.vdf"
    if vdf.is_file():
        try:
            text = vdf.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            text = ""
        for match in re.finditer(r'"path"\s+"([^"]+)"', text):
            path = Path(match.group(1).replace("\\\\", "\\"))
            if path.is_dir():
                roots.append(path)
    return roots


def detect_database_root() -> dict[str, Any]:
    """定位 FM27 安装目录与 ``shared/data/database/db``，并列出可用版本目录。"""
    candidates: list[Path] = []
    env = os.environ.get("SCOUTMIND_FM27_DIR")
    if env:
        candidates.append(Path(env))
    for library in _steam_libraries():
        candidates.append(library / "steamapps" / "common" / "Football Manager 27")
    candidates.extend(
        [
            Path(r"D:\steam\steamapps\common\Football Manager 27"),
            Path(r"C:\Program Files (x86)\Steam\steamapps\common\Football Manager 27"),
            Path(r"C:\Program Files\Steam\steamapps\common\Football Manager 27"),
        ]
    )
    seen: set[str] = set()
    errors: list[str] = []
    for install in candidates:
        key = str(install).lower()
        if key in seen:
            continue
        seen.add(key)
        root = install / "shared" / "data" / "database" / "db"
        if not root.is_dir():
            continue
        versions = sorted(
            (item.name for item in root.iterdir() if item.is_dir() and item.name.isdigit()),
            key=lambda value: int(value),
            reverse=True,
        )
        selected = versions[0] if versions else None
        xml = root / selected / f"{selected}_fm" / f"{selected}_fm.xml" if selected else None
        return {
            "install_dir": str(install),
            "database_root": str(root),
            "versions": versions,
            "selected_version": selected,
            "database_xml": str(xml) if xml and xml.is_file() else None,
            "patch_detected": bool(selected and (root / selected / "lnc").is_dir()),
            "errors": errors,
        }
    return {
        "install_dir": None,
        "database_root": None,
        "versions": [],
        "selected_version": None,
        "database_xml": None,
        "patch_detected": False,
        "errors": ["未找到 Football Manager 27 安装目录"],
    }


def _iter_files(root: Path) -> Iterable[Path]:
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix.lower() in (_TEXT_SUFFIXES | _BINARY_SUFFIXES):
            yield path


def _parse_text(text: str, *, relative: str) -> tuple[dict[str, str], dict[str, str], dict[str, str], int]:
    clubs: dict[str, str] = {}
    short: dict[str, str] = {}
    players: dict[str, str] = {}
    competitions = 0
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _CLUB_LONG.match(stripped)
        if match:
            clubs[match.group(1)] = match.group(2).strip()
            continue
        match = _CLUB_SHORT.match(stripped)
        if match:
            short[match.group(1)] = match.group(2).strip()
            continue
        match = _PLAYER.match(stripped)
        if match:
            common = match.group(3).strip()
            name = common or match.group(2).strip() or match.group(4).strip()
            if name:
                players[match.group(1)] = name
            continue
        if _COMP_LONG.match(stripped):
            competitions += 1
    return clubs, short, players, competitions


def scan_patch(*, force: bool = False) -> ScanResult:
    """扫描已安装数据库目录；内容未变化的文件复用缓存。"""
    detection = detect_database_root()
    result = ScanResult(
        database_root=detection["database_root"],
        install_dir=detection["install_dir"],
        versions=detection["versions"],
        selected_version=detection["selected_version"],
        database_xml=detection["database_xml"],
        patch_detected=detection["patch_detected"],
        errors=list(detection["errors"]),
    )
    if not detection["database_root"] or not detection["selected_version"]:
        return result
    root = Path(detection["database_root"]) / detection["selected_version"]
    cache = _load_cache()
    same_version = cache.get("selected_version") == detection["selected_version"]
    cached_files: dict[str, Any] = cache.get("files", {}) if same_version and not force else {}
    file_payloads: list[dict[str, Any]] = []
    for path in _iter_files(root):
        relative = str(path.relative_to(root))
        try:
            sha = _sha256(path)
        except OSError as exc:
            result.files.append(
                FileResult(relative, path.suffix.lower(), 0, "", "unreadable", False, error=str(exc))
            )
            continue
        suffix = path.suffix.lower()
        if suffix in _BINARY_SUFFIXES:
            # lang_db.dat 是游戏姓名对照表（社区中文名补丁通常直接替换它），
            # 由 lang_db 模块在后台按 SHA-256 增量解析，不走文本行解析。
            is_lang_db = path.name.lower() == "lang_db.dat"
            result.files.append(
                FileResult(
                    relative,
                    suffix,
                    path.stat().st_size,
                    sha,
                    "lang_db" if is_lang_db else "binary",
                    is_lang_db,
                    error=None if is_lang_db else "二进制格式（DBC/DAT）暂无公开结构，未按文本误读",
                )
            )
            continue
        cached = cached_files.get(relative)
        if cached and cached.get("sha256") == sha:
            clubs = dict(cached.get("clubs", {}))
            short = dict(cached.get("short", {}))
            players = dict(cached.get("players", {}))
            competitions = int(cached.get("competitions", 0))
            result.used_cache = True
        else:
            try:
                raw = path.read_bytes()
                text = _decode(raw)
                clubs, short, players, competitions = _parse_text(text, relative=relative)
            except OSError as exc:
                result.files.append(
                    FileResult(relative, suffix, path.stat().st_size, sha, "text", False, error=str(exc))
                )
                continue
        result.files.append(
            FileResult(
                relative,
                suffix,
                path.stat().st_size,
                sha,
                "text",
                True,
                clubs=len(clubs),
                players=len(players),
                competitions=competitions,
            )
        )
        file_payloads.append(
            {
                "path": relative,
                "sha256": sha,
                "clubs": clubs,
                "short": short,
                "players": players,
                "competitions": competitions,
            }
        )
        result.club_names.update(clubs)
        result.club_short_names.update(short)
        result.player_names.update(players)
    result.scanned_at = datetime.now(timezone.utc).isoformat()
    # lang_db.dat 里是游戏自己的姓名对照表；解析成姓名索引后，apply_names 才能把
    # 中文名写进球员表。索引按文件 SHA-256 缓存，文件没变化时几乎不耗时。
    from . import lang_db

    result.lang_db = lang_db.ensure_dictionary(detection["database_root"], detection["selected_version"])
    files_cache = {str(item["path"]): {key: value for key, value in item.items() if key != "path"} for item in file_payloads}
    _write_cache(
        {
            "selected_version": detection["selected_version"],
            "database_root": detection["database_root"],
            "scanned_at": result.scanned_at,
            "files": files_cache,
        }
    )
    return result


def apply_names(session: Session, result: ScanResult) -> dict[str, Any]:
    """把解析到的官方中文名写入应用数据库（保留英文原名）。"""
    club_updated = 0
    club_matched_uids: set[str] = set()
    if result.club_names:
        for club_id, uid in session.execute(select(Club.id, Club.uid)).all():
            zh = result.club_names.get(str(uid))
            if zh:
                session.execute(
                    update(Club)
                    .where(Club.id == club_id)
                    .values(name_zh=zh, name_zh_source=f"fm27_patch_{result.selected_version}")
                )
                club_updated += 1
                club_matched_uids.add(str(uid))

    player_updated = 0
    # 1) LNC 中的 Person Unique ID 精确匹配。
    if result.player_names:
        rows = session.execute(
            select(PlayerInstance.player_id, PlayerInstance.game_unique_id)
            .where(PlayerInstance.game_unique_id.in_(list(result.player_names.keys())))
            .distinct()
        ).all()
        for player_id, uid in rows:
            name = result.player_names.get(str(uid))
            if name:
                session.execute(
                    update(Player)
                    .where(Player.id == player_id)
                    .values(name_zh=name, name_source="fm27_patch_lnc", name_status="VERIFIED_CHINESE_NAME")
                )
                player_updated += 1

    # 2) 官方 lang_db 词典补齐没有中文名的球员（不是翻译，来源可追溯）。
    dictionary_updated = 0
    pending = session.execute(
        select(Player.id, Player.full_name).where(Player.name_zh.is_(None))
    ).all()
    for player_id, full_name in pending:
        resolved = dictionary().resolve_detail(full_name)
        if resolved:
            session.execute(
                update(Player)
                .where(Player.id == player_id)
                .values(
                    name_zh=resolved[0],
                    name_source=resolved[1],
                    name_status="VERIFIED_CHINESE_NAME",
                )
            )
            dictionary_updated += 1
    session.commit()

    total_players = session.scalar(select(func.count()).select_from(Player)) or 0
    named_players = session.scalar(select(func.count()).select_from(Player).where(Player.name_zh.is_not(None))) or 0
    total_clubs = session.scalar(select(func.count()).select_from(Club)) or 0
    named_clubs = session.scalar(select(func.count()).select_from(Club).where(Club.name_zh.is_not(None))) or 0
    return {
        "club_rows_updated": club_updated,
        "club_uids_matched": len(club_matched_uids),
        "player_rows_updated_from_lnc": player_updated,
        "player_rows_updated_from_dictionary": dictionary_updated,
        "players_total": int(total_players),
        "players_with_chinese_name": int(named_players),
        "players_without_chinese_name": int(total_players - named_players),
        "clubs_total": int(total_clubs),
        "clubs_with_chinese_name": int(named_clubs),
        "clubs_without_chinese_name": int(total_clubs - named_clubs),
    }


def cached_status() -> dict[str, Any]:
    """不执行扫描，只返回最近一次扫描报告与当前检测路径。"""
    detection = detect_database_root()
    cache = _load_cache()
    from . import lang_db

    return {
        **detection,
        "scanned_at": cache.get("scanned_at"),
        "cached_version": cache.get("selected_version"),
        "cached_file_count": len(cache.get("files", {}) or {}),
        "lang_db": lang_db.status(),
    }
