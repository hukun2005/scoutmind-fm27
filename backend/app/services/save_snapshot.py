"""游戏运行期间的安全存档快照（V4.5.0）。

本模块只做一件事：把一个可能正被游戏写入的存档，复制成**可证明一致**的只读副本。
它绝不修改、删除、重命名或覆盖原始存档，也不尝试解除游戏的文件锁。

一致性协议（每次尝试）：

1. 记录源文件的大小、修改时间与 SHA-256；
2. 以只读共享方式分块复制到同目录的 ``.partial`` 临时文件，并同步落盘；
3. 重新读取源文件的大小、修改时间与 SHA-256；
4. 只有当“复制前 == 复制后”且“副本哈希 == 源哈希”时才把临时文件原子重命名为正式快照；
5. 任一条件不满足就删除临时文件并在下一次尝试重新开始；超过最大次数返回 ``inconsistent``。

文件系统支持的快照能力（如 VSS）在本模块中不可用：Python 标准库没有可移植接口，
强行调用会要求管理员权限并可能影响游戏。因此这里使用“稳定性检测 + 只读复制 +
复制前后哈希校验”的保守方案；无法证明一致就明确失败，绝不把不一致副本交给 fmsave。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable

from .save_discovery import SAVE_EXTENSIONS

SNAPSHOT_SERVICE_VERSION = "save-snapshot/v1"
DEFAULT_STABILITY_SECONDS = 1.5
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_CLEANUP_KEEP = 5
DEFAULT_CLEANUP_MAX_AGE_DAYS = 14
CHUNK_SIZE = 1024 * 1024


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _sha256_file(path: Path, chunk_size: int = CHUNK_SIZE) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            block = handle.read(chunk_size)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def _signature(path: Path) -> tuple[int, int]:
    """(size, mtime_ns)。"""
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns


def _safe_slug(value: str, limit: int = 48) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("._")
    return (cleaned or "save")[:limit]


@dataclass(frozen=True)
class SaveSnapshotResult:
    """一次安全复制的结果。"""

    status: str
    """``verified`` / ``inconsistent`` / ``blocked`` / ``source_missing``。"""
    source_path: str
    snapshot_path: str | None
    sha256: str | None
    size_bytes: int | None
    source_modified_at: datetime | None
    disk_observed_at: datetime
    attempts: int
    reasons: tuple[str, ...]
    reason: str = "manual"
    manifest_path: str | None = None

    @property
    def verified(self) -> bool:
        return self.status == "verified" and bool(self.snapshot_path) and bool(self.sha256)

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "source_path": self.source_path,
            "snapshot_path": self.snapshot_path,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "source_modified_at": self.source_modified_at.isoformat()
            if self.source_modified_at
            else None,
            "disk_observed_at": self.disk_observed_at.isoformat(),
            "attempts": self.attempts,
            "reasons": list(self.reasons),
            "manifest_path": self.manifest_path,
        }


@dataclass
class SaveSnapshotService:
    """把存档安全复制到受控目录，并保留可审计的 manifest。

    ``destination_root`` 必须由调用方指定（生产环境通常是 ``backend/data/saves``，
    测试/实验使用临时目录）。服务只清理自己目录内、带 manifest 的旧快照。
    """

    destination_root: str | Path
    stability_seconds: float = DEFAULT_STABILITY_SECONDS
    max_attempts: int = DEFAULT_MAX_ATTEMPTS
    keep_latest: int = DEFAULT_CLEANUP_KEEP
    cleanup_max_age_days: int = DEFAULT_CLEANUP_MAX_AGE_DAYS
    #: 仅用于测试注入；生产不传。
    _copy_hook: Callable[[Path, Path], None] | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        self.destination_root = Path(self.destination_root)
        self.destination_root.mkdir(parents=True, exist_ok=True)

    def create_snapshot(
        self, source_path: str | Path, *, reason: str = "manual"
    ) -> SaveSnapshotResult:
        source = Path(source_path)
        reasons: list[str] = []
        if not source.is_file():
            return SaveSnapshotResult(
                status="source_missing",
                source_path=str(source),
                snapshot_path=None,
                sha256=None,
                size_bytes=None,
                source_modified_at=None,
                disk_observed_at=_utcnow(),
                attempts=0,
                reasons=("源存档不存在或不是文件",),
            )
        if source.suffix.lower() not in SAVE_EXTENSIONS:
            reasons.append("扩展名不在 .fm/.sav 之内，仍按只读文件处理")

        destination_dir = self.destination_root / _safe_slug(source.stem)
        destination_dir.mkdir(parents=True, exist_ok=True)

        attempts = 0
        for attempt in range(1, max(1, self.max_attempts) + 1):
            attempts = attempt
            if not self._wait_for_stability(source, reasons):
                continue
            before = self._measure(source)
            if before is None:
                return self._blocked(source, attempts, reasons + ["无法读取源文件状态"])
            size_before, mtime_before, hash_before, modified_at = before

            timestamp = _utcnow().strftime("%Y%m%dT%H%M%S%fZ")
            partial = destination_dir / f"{timestamp}.{hash_before[:12]}.partial"
            final = destination_dir / f"{timestamp}.{hash_before[:12]}.fm"
            try:
                self._copy_readonly(source, partial)
            except OSError as exc:
                reasons.append(f"第 {attempt} 次复制失败：{exc}")
                partial.unlink(missing_ok=True)
                time.sleep(max(0.0, self.stability_seconds))
                continue

            try:
                after = self._measure(source)
                copy_hash = _sha256_file(partial)
            except OSError as exc:
                reasons.append(f"第 {attempt} 次复制后校验失败：{exc}")
                partial.unlink(missing_ok=True)
                continue

            if after is None:
                partial.unlink(missing_ok=True)
                reasons.append(f"第 {attempt} 次复制后无法读取源文件状态")
                continue
            size_after, mtime_after, hash_after, _ = after

            if size_before != size_after or mtime_before != mtime_after:
                partial.unlink(missing_ok=True)
                reasons.append(
                    f"第 {attempt} 次复制期间源文件发生变化（大小 {size_before}->{size_after}，"
                    f"mtime 变化：{mtime_before != mtime_after}），丢弃副本并重试"
                )
                continue
            if hash_before != hash_after or copy_hash != hash_before:
                partial.unlink(missing_ok=True)
                reasons.append(f"第 {attempt} 次复制前后哈希不一致，丢弃副本并重试")
                continue

            os.replace(partial, final)
            manifest = self._write_manifest(
                final,
                source,
                sha256=hash_before,
                size=size_before,
                modified_at=modified_at,
                reason=reason,
                attempts=attempt,
            )
            reasons.append("复制前后源文件状态与 SHA-256 完全一致")
            return SaveSnapshotResult(
                status="verified",
                source_path=str(source),
                snapshot_path=str(final),
                sha256=hash_before,
                size_bytes=size_before,
                source_modified_at=modified_at,
                disk_observed_at=_utcnow(),
                attempts=attempt,
                reasons=tuple(reasons),
                reason=reason,
                manifest_path=str(manifest),
            )

        return SaveSnapshotResult(
            status="inconsistent",
            source_path=str(source),
            snapshot_path=None,
            sha256=None,
            size_bytes=None,
            source_modified_at=None,
            disk_observed_at=_utcnow(),
            attempts=attempts,
            reasons=tuple(reasons + ["多次尝试仍无法证明副本与源文件一致；不交付该副本"]),
        )

    def cleanup(self) -> list[str]:
        """清理本服务目录内过旧/过多的快照；返回被删除的文件路径。

        只处理带 ``.manifest.json`` 的 ``.fm`` 快照；源存档永远不会被删除。
        """
        removed: list[str] = []
        cutoff = time.time() - self.cleanup_max_age_days * 86400
        for directory in self.destination_root.iterdir():
            if not directory.is_dir():
                continue
            snapshots = sorted(
                (item for item in directory.glob("*.fm") if item.is_file()),
                key=lambda item: item.stat().st_mtime,
                reverse=True,
            )
            for index, snapshot in enumerate(snapshots):
                manifest = snapshot.with_suffix(snapshot.suffix + ".manifest.json")
                if not manifest.is_file():
                    continue
                too_many = index >= max(1, self.keep_latest)
                too_old = snapshot.stat().st_mtime < cutoff
                if too_many or too_old:
                    try:
                        snapshot.unlink()
                        manifest.unlink()
                        removed.append(str(snapshot))
                    except OSError:
                        continue
        return removed

    # ------------------------------------------------------------------ 内部

    def _wait_for_stability(self, source: Path, reasons: list[str]) -> bool:
        """在 stability 窗口内观察大小/mtime，未变化才进入复制。"""
        try:
            first = _signature(source)
        except OSError as exc:
            reasons.append(f"无法读取源文件状态：{exc}")
            return False
        if self.stability_seconds > 0:
            time.sleep(self.stability_seconds)
        try:
            second = _signature(source)
        except OSError as exc:
            reasons.append(f"稳定性检查期间无法读取源文件：{exc}")
            return False
        if first != second:
            reasons.append("源文件在稳定性检查窗口内仍在变化，等待下一次尝试")
            return False
        return True

    def _measure(self, path: Path) -> tuple[int, int, str, datetime] | None:
        try:
            stat = path.stat()
            digest = _sha256_file(path)
        except OSError:
            return None
        return (
            stat.st_size,
            stat.st_mtime_ns,
            digest,
            datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
        )

    def _copy_readonly(self, source: Path, destination: Path) -> None:
        if self._copy_hook is not None:
            self._copy_hook(source, destination)
            return
        with source.open("rb") as reader, destination.open("wb") as writer:
            while True:
                block = reader.read(CHUNK_SIZE)
                if not block:
                    break
                writer.write(block)
            writer.flush()
            os.fsync(writer.fileno())

    def _write_manifest(
        self,
        snapshot: Path,
        source: Path,
        *,
        sha256: str,
        size: int,
        modified_at: datetime,
        reason: str,
        attempts: int,
    ) -> Path:
        manifest = snapshot.with_suffix(snapshot.suffix + ".manifest.json")
        payload = {
            "service_version": SNAPSHOT_SERVICE_VERSION,
            "snapshot_path": str(snapshot),
            "source_path": str(source),
            "source_file_name": source.name,
            "sha256": sha256,
            "size_bytes": size,
            "source_modified_at": modified_at.isoformat(),
            "snapshot_taken_at": _utcnow().isoformat(),
            "reason": reason,
            "attempts": attempts,
            "read_only": True,
            "original_modified": False,
        }
        manifest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return manifest

    def _blocked(self, source: Path, attempts: int, reasons: Iterable[str]) -> SaveSnapshotResult:
        return SaveSnapshotResult(
            status="blocked",
            source_path=str(source),
            snapshot_path=None,
            sha256=None,
            size_bytes=None,
            source_modified_at=None,
            disk_observed_at=_utcnow(),
            attempts=attempts,
            reasons=tuple(reasons),
        )


def prune_snapshot_root(root: str | Path, *, keep_latest: int = DEFAULT_CLEANUP_KEEP) -> list[str]:
    """便捷清理入口。"""
    service = SaveSnapshotService(root, keep_latest=keep_latest)
    return service.cleanup()


__all__ = [
    "DEFAULT_MAX_ATTEMPTS",
    "DEFAULT_STABILITY_SECONDS",
    "SNAPSHOT_SERVICE_VERSION",
    "SaveSnapshotResult",
    "SaveSnapshotService",
    "prune_snapshot_root",
]
