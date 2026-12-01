"""存档自动监控与增量重读（V4.5.0）。

监控只观察磁盘事实：文件大小、修改时间、SHA-256、游戏进程与构建信息。
磁盘存档更新与游戏进程内状态可能不同步，因此每个事件都明确记录
``disk_observed_at``；在磁盘快照刷新前，进程内的新状态不会被当成已落盘事实。

安全边界：

* 变化未稳定（仍在写入）时只报告 ``unstable``，不复制；
* 同一份内容（哈希相同）只快照一次，避免重复写入与无意义的大文件复制；
* 快照本身由 :class:`~app.services.save_snapshot.SaveSnapshotService` 完成，
  未通过一致性校验的副本不会出现在事件里。
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable

from .save_discovery import (
    DiscoveryResult,
    SaveCandidate,
    SaveDiscoveryService,
    is_fm_game_running,
)
from .save_snapshot import SaveSnapshotResult, SaveSnapshotService

WATCH_EVENT_KINDS = (
    "baseline",
    "snapshot_created",
    "unstable",
    "unchanged",
    "blocked",
    "disappeared",
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class SaveWatchEvent:
    """一次监控轮询产生的可审计事件。"""

    kind: str
    path: str
    observed_at: datetime
    fingerprint: tuple[int, int] | None
    previous_fingerprint: tuple[int, int] | None
    sha256: str | None = None
    snapshot: SaveSnapshotResult | None = None
    game_running: bool = False
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "path": self.path,
            "observed_at": self.observed_at.isoformat(),
            "fingerprint": list(self.fingerprint) if self.fingerprint else None,
            "previous_fingerprint": list(self.previous_fingerprint)
            if self.previous_fingerprint
            else None,
            "sha256": self.sha256,
            "snapshot": self.snapshot.to_dict() if self.snapshot else None,
            "game_running": self.game_running,
            "reasons": list(self.reasons),
        }


@dataclass
class SaveWatchService:
    """轮询式存档监控。

    使用 ``poll()`` 做单次检查，或 ``watch(stop_event, on_event)`` 在后台线程中运行。
    状态只保存在内存里；断点续传由调用方根据事件重建（哈希是幂等键）。
    """

    discovery: SaveDiscoveryService
    snapshot_service: SaveSnapshotService
    targets: tuple[str | Path, ...] | None = None
    interval_seconds: float = 30.0
    #: 可选的持久化状态文件：进程重启后从上次基线继续，避免重复快照。
    state_path: str | Path | None = None
    _last_fingerprints: dict[str, tuple[int, int]] = field(default_factory=dict, repr=False)
    _last_hashes: dict[str, str] = field(default_factory=dict, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __post_init__(self) -> None:
        self._load_state()

    def poll(self) -> list[SaveWatchEvent]:
        result = self.discovery.discover()
        events: list[SaveWatchEvent] = []
        observed_at = _utcnow()
        game_running = result.game_running
        for candidate in self._select_targets(result):
            events.append(self._poll_candidate(candidate, observed_at, game_running))
        self._save_state()
        return events

    def watch(
        self,
        stop_event: threading.Event,
        on_event: Callable[[SaveWatchEvent], None] | None = None,
        *,
        max_ticks: int | None = None,
    ) -> None:
        """阻塞轮询；``stop_event`` 置位后安全退出。"""
        ticks = 0
        while not stop_event.is_set():
            for event in self.poll():
                if on_event is not None:
                    on_event(event)
            ticks += 1
            if max_ticks is not None and ticks >= max_ticks:
                return
            stop_event.wait(max(0.1, self.interval_seconds))

    # ------------------------------------------------------------------ 内部

    def _load_state(self) -> None:
        if not self.state_path:
            return
        path = Path(self.state_path)
        if not path.is_file():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        fingerprints = data.get("fingerprints") or {}
        hashes = data.get("hashes") or {}
        self._last_fingerprints = {
            str(key): (int(value[0]), int(value[1]))
            for key, value in fingerprints.items()
            if isinstance(value, list) and len(value) == 2
        }
        self._last_hashes = {
            str(key): str(value) for key, value in hashes.items() if value
        }

    def _save_state(self) -> None:
        if not self.state_path:
            return
        path = Path(self.state_path)
        payload = {
            "service_version": "save-watch/v1",
            "updated_at": _utcnow().isoformat(),
            "fingerprints": {
                key: [value[0], value[1]] for key, value in self._last_fingerprints.items()
            },
            "hashes": self._last_hashes,
        }
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(path.suffix + ".tmp")
            temporary.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            os.replace(temporary, path)
        except OSError:
            # 状态持久化失败不应中断监控；下一轮仍可用内存状态继续。
            return

    def _select_targets(self, result: DiscoveryResult) -> list[SaveCandidate]:
        if self.targets:
            wanted = {str(Path(item)).lower() for item in self.targets}
            matched = [
                candidate
                for candidate in result.candidates
                if str(candidate.path).lower() in wanted
            ]
            return matched
        if result.current is not None:
            return [result.current]
        if result.most_likely is not None:
            # 多重候选时只监控“最可能”的一个，并保持身份未验证的语义。
            return [result.most_likely]
        return []

    def _poll_candidate(
        self, candidate: SaveCandidate, observed_at: datetime, game_running: bool
    ) -> SaveWatchEvent:
        key = str(candidate.path).lower()
        fingerprint = (candidate.size_bytes, int(candidate.modified_at.timestamp() * 1_000_000))
        with self._lock:
            previous = self._last_fingerprints.get(key)
            self._last_fingerprints[key] = fingerprint

        if previous is None:
            return SaveWatchEvent(
                kind="baseline",
                path=str(candidate.path),
                observed_at=observed_at,
                fingerprint=fingerprint,
                previous_fingerprint=None,
                game_running=game_running,
                reasons=("首次观察，仅建立基线，不触发快照",),
            )
        if previous == fingerprint:
            return SaveWatchEvent(
                kind="unchanged",
                path=str(candidate.path),
                observed_at=observed_at,
                fingerprint=fingerprint,
                previous_fingerprint=previous,
                game_running=game_running,
                reasons=("文件大小与修改时间未变化",),
            )

        snapshot = self.snapshot_service.create_snapshot(candidate.path, reason="watch")
        if snapshot.status == "verified":
            with self._lock:
                if self._last_hashes.get(key) == snapshot.sha256:
                    return SaveWatchEvent(
                        kind="unchanged",
                        path=str(candidate.path),
                        observed_at=observed_at,
                        fingerprint=fingerprint,
                        previous_fingerprint=previous,
                        sha256=snapshot.sha256,
                        game_running=game_running,
                        reasons=("内容哈希与上一次快照相同，抑制重复写入",),
                    )
                self._last_hashes[key] = snapshot.sha256 or ""
            return SaveWatchEvent(
                kind="snapshot_created",
                path=str(candidate.path),
                observed_at=observed_at,
                fingerprint=fingerprint,
                previous_fingerprint=previous,
                sha256=snapshot.sha256,
                snapshot=snapshot,
                game_running=game_running,
                reasons=("检测到磁盘存档更新，已创建一致性校验通过的快照",),
            )
        kind = "unstable" if snapshot.status == "inconsistent" else "blocked"
        return SaveWatchEvent(
            kind=kind,
            path=str(candidate.path),
            observed_at=observed_at,
            fingerprint=fingerprint,
            previous_fingerprint=previous,
            snapshot=snapshot,
            game_running=game_running,
            reasons=snapshot.reasons,
        )


def content_fingerprint(path: str | Path) -> str:
    """内容哈希（大文件分块），用于跨进程去重。"""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            block = handle.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


__all__ = [
    "SaveWatchEvent",
    "SaveWatchService",
    "WATCH_EVENT_KINDS",
    "content_fingerprint",
]
