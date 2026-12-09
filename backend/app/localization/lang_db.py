"""FM27 语言库中文姓名索引（V6.6.2）。

玩家安装目录里的 ``lang_db.dat`` 是游戏自己的姓名对照表；社区中文名补丁（爆棚）
通常直接替换这个文件。本模块只读解析该文件，把「英文词条 → 中文译名」组成词典并
缓存到应用数据目录，供 :mod:`app.localization.player_name_zh` 在展示姓名时使用。

约束：

* 只读；不修改游戏文件，也不重新安装补丁；
* 只使用游戏自身给出的译名，不做机器翻译；
* 同一个英文词条出现多个译法时取出现次数最多的一种，次数并列则视为无法确定；
* 解析结果按 ``lang_db.dat`` 的 SHA-256 缓存，文件未变化时直接复用。
"""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
import threading
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..config import settings
from . import player_name_zh

logger = logging.getLogger(__name__)

LANG_DB_NAME = "lang_db.dat"
_CACHE_DIR = "fm_name_patch"
_CACHE_NAME = "lang_db_dictionary.json.gz"
_META_NAME = "lang_db_dictionary.meta.json"
_MARKER = b"\xff\xff\xff\xff"
_ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"

_state_lock = threading.Lock()
_build_lock = threading.Lock()


@dataclass
class DictionaryStatus:
    """最近一次语言库索引的状态。"""

    path: str | None = None
    source_sha256: str | None = None
    built_at: str | None = None
    tokens: int = 0
    shared: int = 0
    first: int = 0
    last: int = 0
    valid: bool = False
    building: bool = False
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "source_sha256": self.source_sha256,
            "built_at": self.built_at,
            "tokens": self.tokens,
            "shared": self.shared,
            "first": self.first,
            "last": self.last,
            "valid": self.valid,
            "building": self.building,
            "error": self.error,
        }


_status = DictionaryStatus()


def status() -> dict[str, Any]:
    """返回语言库索引状态（不触发扫描）。"""
    with _state_lock:
        return _status.to_dict()


def locate(database_root: str | None, version: str | None) -> Path | None:
    """在 ``<db>/<version>/<version>_fm`` 下定位 ``lang_db.dat``。"""
    if not database_root or not version:
        return None
    path = Path(database_root) / version / f"{version}_fm" / LANG_DB_NAME
    return path if path.is_file() else None


def _cache_dir() -> Path:
    return Path(settings.data_dir) / _CACHE_DIR


def _cache_path() -> Path:
    return _cache_dir() / _CACHE_NAME


def _meta_path() -> Path:
    return _cache_dir() / _META_NAME


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def decompress(path: Path) -> bytes:
    """解压 ``lang_db.dat`` 内的 zstd 帧；遇到非 zstd 段时保留已解压内容。"""
    import zstandard as zstd

    raw = path.read_bytes()
    offset = raw.find(_ZSTD_MAGIC)
    if offset < 0:
        raise ValueError(f"{path} 不是 zstd 压缩的语言库")
    chunks: list[bytes] = []
    dctx = zstd.ZstdDecompressor()
    with path.open("rb") as handle:
        handle.seek(offset)
        reader = dctx.stream_reader(handle, read_across_frames=True)
        try:
            while True:
                block = reader.read(8 << 20)
                if not block:
                    break
                chunks.append(block)
        except Exception:  # noqa: BLE001 - 文件尾部可能夹有非 zstd 段
            pass
    return b"".join(chunks)


def _is_cjk(text: str) -> bool:
    return all("\u3000" <= ch <= "\u9fff" or ch in "·-.'’ " for ch in text)


def _parse_group(data: bytes, pos: int) -> tuple[str, list[str]] | None:
    """解析紧跟在 ``0xFFFFFFFF`` 之后的一条姓名词组记录。"""
    if pos + 7 > len(data):
        return None
    zh_len = int.from_bytes(data[pos + 3:pos + 7], "little")
    if not (2 <= zh_len <= 160) or pos + 7 + zh_len > len(data):
        return None
    try:
        zh = data[pos + 7:pos + 7 + zh_len].decode("utf-8")
    except UnicodeDecodeError:
        return None
    if not zh or not _is_cjk(zh):
        return None
    cursor = pos + 7 + zh_len
    entries: list[str] = []
    while True:
        skipped = 0
        while skipped < 8 and cursor < len(data) and data[cursor] == 0:
            cursor += 1
            skipped += 1
        if data[cursor:cursor + 4] == _MARKER:
            break
        if cursor + 4 > len(data):
            break  # 记录延伸到文件末尾，没有后续分隔符
        size = int.from_bytes(data[cursor:cursor + 4], "little")
        if not (1 <= size <= 80) or cursor + 4 + size > len(data):
            return None
        try:
            entry = data[cursor + 4:cursor + 4 + size].decode("utf-8")
        except UnicodeDecodeError:
            return None
        if not entry or not any(ch.isalpha() for ch in entry) or any(ch.isdigit() for ch in entry):
            return None
        entries.append(entry)
        cursor += 4 + size
        if len(entries) > 8:
            return None
    if not entries:
        return None
    return zh, entries


def parse_components(data: bytes) -> dict[str, Counter]:
    """扫描姓名词组，返回 ``英文词条 → Counter(中文译名)``。"""
    components: dict[str, Counter] = defaultdict(Counter)
    pos = data.find(_MARKER)
    while pos >= 0:
        parsed = _parse_group(data, pos + 4)
        if parsed:
            zh, entries = parsed
            if "·" not in zh:
                for entry in entries:
                    token = entry.strip().lower()
                    if token and not any("\u4e00" <= ch <= "\u9fff" for ch in token):
                        components[token][zh] += 1
        pos = data.find(_MARKER, pos + 4)
    return components


def _majority(candidates: Counter | None) -> str | None:
    """取唯一多数译名；并列时返回 ``None``。"""
    if not candidates:
        return None
    ranked = candidates.most_common()
    if len(ranked) == 1:
        return ranked[0][0]
    if ranked[0][1] > ranked[1][1]:
        return ranked[0][0]
    return None


def build_payload(path: Path, data: bytes, source_sha256: str) -> dict[str, Any]:
    """把语言库解析结果组织成与内置词典相同的结构。"""
    components = parse_components(data)
    names: dict[str, str] = {}
    for token, counter in components.items():
        choice = _majority(counter)
        if choice:
            names[token] = choice
    # 名/姓两个位置译法一致时合并，减少发布文件体积与查找分支。
    shared = dict(sorted(names.items()))
    payload: dict[str, Any] = {
        "version": 1,
        "source": "fm27_lang_db_runtime",
        "source_path": str(path),
        "source_sha256": source_sha256,
        "built_at": datetime.now(timezone.utc).isoformat(),
        "exact": {},
        "shared": shared,
        "first": {},
        "last": {},
        "stats": {"tokens": len(components), "resolved": len(shared)},
    }
    return payload


def _write_cache(payload: dict[str, Any]) -> None:
    directory = _cache_dir()
    directory.mkdir(parents=True, exist_ok=True)
    temp = _cache_path().with_suffix(".json.gz.tmp")
    with gzip.open(temp, "wt", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    os.replace(temp, _cache_path())
    meta = {
        key: payload.get(key)
        for key in ("source_path", "source_sha256", "built_at", "stats", "source")
    }
    _meta_path().write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


def _load_cache() -> dict[str, Any] | None:
    if not _cache_path().is_file() or not _meta_path().is_file():
        return None
    try:
        meta = json.loads(_meta_path().read_text(encoding="utf-8"))
        payload = json.load(gzip.open(_cache_path(), "rt", encoding="utf-8"))
    except (OSError, ValueError):
        return None
    payload.update({"source_sha256": meta.get("source_sha256"), "built_at": meta.get("built_at")})
    return payload


def _register(payload: dict[str, Any]) -> None:
    player_name_zh.set_user_dictionary(payload)
    global _status
    stats = payload.get("stats") or {}
    with _state_lock:
        _status = DictionaryStatus(
            path=payload.get("source_path"),
            source_sha256=payload.get("source_sha256"),
            built_at=payload.get("built_at"),
            tokens=int(stats.get("tokens") or 0),
            shared=len(payload.get("shared") or {}),
            first=len(payload.get("first") or {}),
            last=len(payload.get("last") or {}),
            valid=True,
        )


def ensure_dictionary(
    database_root: str | None,
    version: str | None,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """确保语言库索引已构建并注册；内容未变化时直接复用缓存。

    供启动时的后台线程调用：解析约 327 MB 姓名表需要数十秒，不阻塞 API 启动。
    """
    global _status
    path = locate(database_root, version)
    if path is None:
        with _state_lock:
            _status.path = None
            _status.error = "未找到 lang_db.dat"
            _status.valid = False
        return status()
    with _build_lock:
        with _state_lock:
            _status.building = True
            _status.error = None
        started = time.monotonic()
        try:
            digest = _sha256(path)
            cached = None if force else _load_cache()
            if cached and cached.get("source_sha256") == digest:
                _register(cached)
                cached["used_cache"] = True
                logger.info("lang_db 索引命中缓存：%s", path)
                return status()
            data = decompress(path)
            payload = build_payload(path, data, digest)
            _write_cache(payload)
            _register(payload)
            logger.info(
                "lang_db 索引已重建：%s（%d 个词条，用时 %.1fs）",
                path,
                len(payload["shared"]),
                time.monotonic() - started,
            )
            return status()
        except Exception as exc:  # noqa: BLE001 - 索引失败不能影响启动
            logger.warning("lang_db 索引失败：%s", exc)
            with _state_lock:
                _status.error = str(exc)
                _status.valid = False
            return status()
        finally:
            with _state_lock:
                _status.building = False


def start_background(database_root: str | None, version: str | None) -> threading.Thread | None:
    """启动后台索引线程；同一时间只允许一个。"""
    with _state_lock:
        if _status.building:
            return None
    thread = threading.Thread(
        target=ensure_dictionary,
        args=(database_root, version),
        name="lang-db-index",
        daemon=True,
    )
    thread.start()
    return thread
