"""存档自动监控与增量读取的宿主（V4.5.1）。

定位：把 V4.5.0 的轮询组件 (:class:`SaveWatchService`) 变成有生命周期、可恢复、
可被桌面运行时托管的服务，而不是靠用户手动执行 Python 脚本。

生命周期：

``WAITING_FOR_GAME`` → ``GAME_RUNNING`` → ``WAITING_FOR_SAVE`` → ``READING``
→ ``COMPLETED``；异常时进入 ``READ_FAILED`` / ``IDENTITY_CONFLICT``；
用户操作或用户请求时进入 ``PAUSED_BY_USER``；进程重启后进入 ``RECOVERING``。

安全边界：

* 只处理 ``verified`` 快照；未通过一致性校验的副本不会被读取；
* 同一快照哈希只读一次（幂等）；重复运行不产生重复数据；
* 存档身份不是 ``VERIFIED`` 时只做只读研究，不自动写入活动事实库；
* 不修改、不删除、不强制解锁原始存档。

本模块不直接访问数据库；读取与写入由调用方注入的回调完成。
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from .contract_events import ChainRecord, ContractChainInput
from .save_identity_binding import AMBIGUOUS, MISMATCHED, VERIFIED
from .save_snapshot import SaveSnapshotResult
from .save_watch import SaveWatchEvent, SaveWatchService

#: 面向用户/UI 的运行状态（不暴露底层术语）。
PHASE_WAITING_FOR_GAME = "WAITING_FOR_GAME"
PHASE_GAME_RUNNING = "GAME_RUNNING"
PHASE_WAITING_FOR_SAVE = "WAITING_FOR_SAVE"
PHASE_READING = "READING"
PHASE_COMPLETED = "COMPLETED"
PHASE_PAUSED_BY_USER = "PAUSED_BY_USER"
PHASE_IDENTITY_CONFLICT = "IDENTITY_CONFLICT"
PHASE_READ_FAILED = "READ_FAILED"
PHASE_RECOVERING = "RECOVERING"
PHASE_STOPPED = "STOPPED"

PHASES = (
    PHASE_WAITING_FOR_GAME,
    PHASE_GAME_RUNNING,
    PHASE_WAITING_FOR_SAVE,
    PHASE_READING,
    PHASE_COMPLETED,
    PHASE_PAUSED_BY_USER,
    PHASE_IDENTITY_CONFLICT,
    PHASE_READ_FAILED,
    PHASE_RECOVERING,
    PHASE_STOPPED,
)

#: UI 展示文案：普通用户不需要看到底层技术名词。
PHASE_LABELS = {
    PHASE_WAITING_FOR_GAME: "等待游戏启动",
    PHASE_GAME_RUNNING: "游戏运行中，等待存档载入",
    PHASE_WAITING_FOR_SAVE: "等待游戏保存",
    PHASE_READING: "正在读取新存档",
    PHASE_COMPLETED: "读取完成",
    PHASE_PAUSED_BY_USER: "已暂停（用户操作中）",
    PHASE_IDENTITY_CONFLICT: "存档身份冲突，已停止自动写入",
    PHASE_READ_FAILED: "读取失败，正在自动重试",
    PHASE_RECOVERING: "正在恢复上次任务",
    PHASE_STOPPED: "监控已停止",
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _fingerprint_record(record: ChainRecord) -> str:
    basis = "|".join(
        [
            str(record.club_uid or ""),
            record.start.isoformat() if record.start else "",
            record.end.isoformat() if record.end else "",
            f"{record.wage:.6f}" if record.wage is not None else "",
        ]
    )
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:24]


def chain_fingerprints(items: Iterable[ContractChainInput]) -> dict[str, list[str]]:
    """把合同链压缩成“球员 UID → 记录指纹列表”，用于增量比较。"""
    result: dict[str, list[str]] = {}
    for item in items:
        if item.player_uid is None:
            continue
        result[str(item.player_uid)] = sorted(_fingerprint_record(record) for record in item.chain)
    return result


@dataclass(frozen=True)
class IncrementalDiff:
    """两次扫描之间的增量摘要。只描述差异，不解释原因。"""

    added_players: tuple[str, ...]
    new_contracts: int
    removed_contracts: int
    unchanged_players: int
    absent_players: tuple[str, ...]
    current_players: int

    @property
    def is_empty(self) -> bool:
        return not self.added_players and self.new_contracts == 0 and self.removed_contracts == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "added_players": len(self.added_players),
            "new_contracts": self.new_contracts,
            "removed_contracts": self.removed_contracts,
            "unchanged_players": self.unchanged_players,
            "absent_players": len(self.absent_players),
            "current_players": self.current_players,
            "is_empty": self.is_empty,
        }


def diff_chain_fingerprints(
    previous: Mapping[str, list[str]],
    current: Mapping[str, list[str]],
) -> IncrementalDiff:
    """计算增量。

    * ``new_contracts``：当前球员记录指纹中未出现过的条数；
    * ``removed_contracts``：上一版本有、当前版本消失的记录条数（可能是合同结束/修正，
      不直接断言“解约”）；
    * ``absent_players``：上一版本存在、当前版本完全消失的球员（可能退役/离开联赛）。
    """
    added = [uid for uid in current if uid not in previous]
    absent = [uid for uid in previous if uid not in current]
    new_contracts = 0
    removed_contracts = 0
    unchanged = 0
    for uid, fingerprints in current.items():
        old = previous.get(uid)
        if old is None:
            new_contracts += len(fingerprints)
            continue
        old_set = set(old)
        new_set = set(fingerprints)
        new_contracts += len(new_set - old_set)
        removed_contracts += len(old_set - new_set)
        if old_set == new_set:
            unchanged += 1
    return IncrementalDiff(
        added_players=tuple(sorted(added)),
        new_contracts=new_contracts,
        removed_contracts=removed_contracts,
        unchanged_players=unchanged,
        absent_players=tuple(sorted(absent)),
        current_players=len(current),
    )


#: 读取回调：输入已验证快照路径，输出合同链与可选元数据。
ReadCallback = Callable[[Path], Any]


@dataclass
class SupervisorState:
    phase: str = PHASE_WAITING_FOR_GAME
    last_snapshot_sha256: str | None = None
    last_snapshot_path: str | None = None
    last_read_at: str | None = None
    last_error: str | None = None
    consecutive_failures: int = 0
    pending_snapshot_path: str | None = None
    processed_snapshot_hashes: list[str] = field(default_factory=list)
    contract_fingerprints: dict[str, list[str]] = field(default_factory=dict)
    last_diff: dict[str, Any] = field(default_factory=dict)
    paused_by_user: bool = False
    game_running: bool = False
    total_reads: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "phase": self.phase,
            "last_snapshot_sha256": self.last_snapshot_sha256,
            "last_snapshot_path": self.last_snapshot_path,
            "last_read_at": self.last_read_at,
            "last_error": self.last_error,
            "consecutive_failures": self.consecutive_failures,
            "pending_snapshot_path": self.pending_snapshot_path,
            "processed_snapshot_hashes": self.processed_snapshot_hashes[-20:],
            "contract_players": len(self.contract_fingerprints),
            "last_diff": self.last_diff,
            "paused_by_user": self.paused_by_user,
            "game_running": self.game_running,
            "total_reads": self.total_reads,
        }


@dataclass
class SaveWatchSupervisor:
    """监控宿主。

    ``reader`` 是唯一读取入口；未注入时只做生命周期观察，不读取任何数据。
    ``on_snapshot`` 可选回调，用于把结果写入数据库（由调用方保证身份已验证）。
    """

    watch: SaveWatchService
    state_path: str | Path | None = None
    reader: ReadCallback | None = None
    on_snapshot: Callable[[SaveSnapshotResult, IncrementalDiff], None] | None = None
    #: 身份状态由上层注入；非 VERIFIED 时进入 IDENTITY_CONFLICT，不自动读取写入。
    identity_status: str | None = None
    _state: SupervisorState = field(default_factory=SupervisorState)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __post_init__(self) -> None:
        self._load_state()
        if self._state.phase != PHASE_STOPPED:
            self._state.phase = PHASE_RECOVERING

    # ------------------------------------------------------------------ 生命周期

    def start(self) -> dict[str, Any]:
        with self._lock:
            if self._state.phase == PHASE_STOPPED:
                self._state.phase = PHASE_RECOVERING
            self._state.paused_by_user = False
            self._save_state()
        return self.status()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._state.phase = PHASE_STOPPED
            self._save_state()
        return self.status()

    def pause_for_user(self, reason: str = "user_interaction") -> dict[str, Any]:
        with self._lock:
            self._state.paused_by_user = True
            self._state.phase = PHASE_PAUSED_BY_USER
            self._state.last_error = reason
            self._save_state()
        return self.status()

    def resume(self) -> dict[str, Any]:
        with self._lock:
            self._state.paused_by_user = False
            if self._state.phase == PHASE_PAUSED_BY_USER:
                self._state.phase = PHASE_WAITING_FOR_SAVE
            self._save_state()
        return self.status()

    def set_identity_status(self, status: str | None) -> None:
        with self._lock:
            self.identity_status = status
            if status in {AMBIGUOUS, MISMATCHED}:
                self._state.phase = PHASE_IDENTITY_CONFLICT
            elif status == VERIFIED and self._state.phase == PHASE_IDENTITY_CONFLICT:
                self._state.phase = PHASE_WAITING_FOR_SAVE
            self._save_state()

    def tick(self) -> dict[str, Any]:
        """执行一次轮询；返回可审计状态。"""
        with self._lock:
            if self._state.phase == PHASE_STOPPED or self._state.paused_by_user:
                return self.status()
            if self.identity_status in {AMBIGUOUS, MISMATCHED}:
                self._state.phase = PHASE_IDENTITY_CONFLICT
                self._save_state()
                return self.status()

            # 读取失败后，同一已验证快照可以在下一轮自动重试；不需要等文件再次变化。
            if self._state.phase == PHASE_READ_FAILED and self._state.pending_snapshot_path:
                self._retry_pending()
                self._save_state()
                return self.status()

            events = self.watch.poll()
            self._state.game_running = any(event.game_running for event in events) if events else False
            if not self._state.game_running:
                self._state.phase = PHASE_WAITING_FOR_GAME

            for event in events:
                self._apply_event(event)
            self._save_state()
            return self.status()

    def _apply_event(self, event: SaveWatchEvent) -> None:
        if event.kind == "snapshot_created" and event.snapshot is not None:
            self._process_snapshot(event.snapshot)
        elif event.kind in {"unstable", "blocked"}:
            self._state.phase = PHASE_WAITING_FOR_SAVE
            self._state.last_error = "；".join(event.reasons) or event.kind
        elif event.kind == "disappeared":
            self._state.phase = PHASE_WAITING_FOR_SAVE
            self._state.last_error = "存档文件暂时不可见，可能在保存或移动中"
        elif event.kind in {"baseline", "unchanged"} and self._state.phase in {
            PHASE_RECOVERING,
            PHASE_WAITING_FOR_GAME,
        }:
            self._state.phase = PHASE_WAITING_FOR_SAVE

    def _retry_pending(self) -> None:
        pending = self._state.pending_snapshot_path
        if not pending or not Path(pending).is_file():
            self._state.pending_snapshot_path = None
            self._state.phase = PHASE_WAITING_FOR_SAVE
            return
        snapshot = SaveSnapshotResult(
            status="verified",
            source_path=self._state.last_snapshot_path or pending,
            snapshot_path=pending,
            sha256=self._state.last_snapshot_sha256,
            size_bytes=None,
            source_modified_at=None,
            disk_observed_at=_utcnow(),
            attempts=1,
            reasons=("retry_pending_snapshot",),
        )
        self._process_snapshot(snapshot)

    def _process_snapshot(self, snapshot: SaveSnapshotResult) -> None:
        sha = snapshot.sha256
        if not sha or not snapshot.snapshot_path:
            self._state.phase = PHASE_READ_FAILED
            self._state.last_error = "快照缺少哈希或路径"
            return
        if sha in self._state.processed_snapshot_hashes:
            self._state.phase = PHASE_COMPLETED
            self._state.last_error = None
            return
        if self.reader is None:
            self._state.phase = PHASE_COMPLETED
            self._state.last_snapshot_sha256 = sha
            self._state.last_snapshot_path = snapshot.source_path
            self._state.last_read_at = _utcnow().isoformat()
            self._state.last_error = None
            self._record_processed(sha)
            return

        self._state.phase = PHASE_READING
        self._state.pending_snapshot_path = str(snapshot.snapshot_path)
        try:
            payload = self.reader(Path(snapshot.snapshot_path))
            items = getattr(payload, "items", payload)
            current = chain_fingerprints(items)
            previous = self._state.contract_fingerprints
            diff = diff_chain_fingerprints(previous, current)
            if self.on_snapshot is not None:
                self.on_snapshot(snapshot, diff)
            self._state.contract_fingerprints = current
            self._state.last_diff = diff.to_dict()
            self._state.last_snapshot_sha256 = sha
            self._state.last_snapshot_path = snapshot.source_path
            self._state.last_read_at = _utcnow().isoformat()
            self._state.last_error = None
            self._state.consecutive_failures = 0
            self._state.total_reads += 1
            self._state.pending_snapshot_path = None
            self._state.phase = PHASE_COMPLETED
            self._record_processed(sha)
        except Exception as exc:  # noqa: BLE001 - 读取失败必须可恢复，不能让监控线程崩溃
            self._state.consecutive_failures += 1
            self._state.last_error = f"{type(exc).__name__}: {exc}"
            self._state.last_snapshot_sha256 = sha
            self._state.last_snapshot_path = snapshot.source_path
            self._state.pending_snapshot_path = str(snapshot.snapshot_path)
            self._state.phase = PHASE_READ_FAILED

    def _record_processed(self, sha: str) -> None:
        if sha in self._state.processed_snapshot_hashes:
            return
        self._state.processed_snapshot_hashes.append(sha)
        # 只保留最近 200 个哈希，避免状态文件无限增长。
        self._state.processed_snapshot_hashes = self._state.processed_snapshot_hashes[-200:]

    # ------------------------------------------------------------------ 状态

    def status(self) -> dict[str, Any]:
        state = self._state
        return {
            "phase": state.phase,
            "label": PHASE_LABELS.get(state.phase, state.phase),
            "paused_by_user": state.paused_by_user,
            "game_running": state.game_running,
            "identity_status": self.identity_status,
            "last_read_at": state.last_read_at,
            "last_snapshot_sha256": state.last_snapshot_sha256,
            "last_error": state.last_error,
            "consecutive_failures": state.consecutive_failures,
            "pending_snapshot": state.pending_snapshot_path is not None,
            "processed_snapshots": len(state.processed_snapshot_hashes),
            "tracked_players": len(state.contract_fingerprints),
            "total_reads": state.total_reads,
            "last_diff": state.last_diff,
            "service_version": "save-watch-supervisor/v1",
        }

    def _state_file(self) -> Path | None:
        return Path(self.state_path) if self.state_path else None

    def _load_state(self) -> None:
        path = self._state_file()
        if path is None or not path.is_file():
            return
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        fingerprints = payload.get("contract_fingerprints") or {}
        self._state = SupervisorState(
            phase=str(payload.get("phase") or PHASE_RECOVERING),
            last_snapshot_sha256=payload.get("last_snapshot_sha256"),
            last_snapshot_path=payload.get("last_snapshot_path"),
            last_read_at=payload.get("last_read_at"),
            last_error=payload.get("last_error"),
            consecutive_failures=int(payload.get("consecutive_failures") or 0),
            pending_snapshot_path=payload.get("pending_snapshot_path"),
            processed_snapshot_hashes=list(payload.get("processed_snapshot_hashes") or []),
            contract_fingerprints={
                str(key): [str(item) for item in value]
                for key, value in fingerprints.items()
                if isinstance(value, list)
            },
            last_diff=payload.get("last_diff") or {},
            paused_by_user=bool(payload.get("paused_by_user")),
            game_running=bool(payload.get("game_running")),
            total_reads=int(payload.get("total_reads") or 0),
        )

    def _save_state(self) -> None:
        path = self._state_file()
        if path is None:
            return
        payload = {
            "service_version": "save-watch-supervisor/v1",
            "updated_at": _utcnow().isoformat(),
            **self._state.to_dict(),
            "contract_fingerprints": self._state.contract_fingerprints,
        }
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(path.suffix + ".tmp")
            temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            os.replace(temporary, path)
        except OSError:
            return


__all__ = [
    "IncrementalDiff",
    "PHASES",
    "PHASE_COMPLETED",
    "PHASE_GAME_RUNNING",
    "PHASE_IDENTITY_CONFLICT",
    "PHASE_LABELS",
    "PHASE_PAUSED_BY_USER",
    "PHASE_READING",
    "PHASE_READ_FAILED",
    "PHASE_RECOVERING",
    "PHASE_STOPPED",
    "PHASE_WAITING_FOR_GAME",
    "PHASE_WAITING_FOR_SAVE",
    "SaveWatchSupervisor",
    "SupervisorState",
    "chain_fingerprints",
    "diff_chain_fingerprints",
]
