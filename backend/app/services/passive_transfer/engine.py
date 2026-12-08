"""V4.5.3 被动式后台实时同步引擎。

``BackgroundTransferIntelligenceEngine`` 是后端唯一的“被动读取”入口：

1. 自动发现 FM27 进程与存档（不操作游戏界面、不读内存、不改存档）；
2. 识别五层身份；身份不确认时只做只读诊断，**不写入活动事实库**；
3. 存档文件变化时才生成快照并增量读取（不在每秒钟重扫 8 万球员）；
4. 把来源观测交给 :class:`GlobalTransferEventCaptureEngine` 落库；
5. 只有已验证成交才进入 AI 学习；
6. 全程记录耗时、CPU、失败与退避，必要时自动降频或停止读取。

真实限制（必须如实呈现，见 v4.5.3 文档）：

* FM27 只在“存档”时把数据写入磁盘，因此被动读取是**存档驱动**的，
  游戏内尚未保存的变化不可见；
* fmsave 不提供全球已完成转会记录（无交易类型、无金额、无独立证据），
  合同链的俱乐部变更只能作为 ``PENDING`` 候选。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...models import (
    Club,
    DataSourceHealth,
    FmSave,
    GlobalTransferEvent,
    PassiveSyncState,
    Transfer,
    TransferLearningEvent,
    User,
)
from ...utils import utcnow
from ..save_discovery import SaveDiscoveryService
from ..currency.monitor import get_currency_monitor
from ..save_identity_binding import RuntimeSaveMatcher, RuntimeSessionIdentity
from ..save_snapshot import SaveSnapshotService
from ..transfer_windows import country_for_nation_id
from . import identity as identity_probe
from .event_capture import GlobalTransferEventCaptureEngine
from .learning_bridge import bridge_verified_events
from .sources import SOURCE_CAPABILITIES, SaveFacts, read_save_facts

ENGINE_VERSION = "passive-transfer-1"

WAITING_FOR_GAME = "WAITING_FOR_GAME"
IDENTITY_AMBIGUOUS = "IDENTITY_AMBIGUOUS"
MONITORING = "MONITORING"
SYNCING = "SYNCING"
THROTTLED = "THROTTLED"
PAUSED = "PAUSED"
ERROR = "ERROR"


@dataclass
class BackgroundSyncConfig:
    active_save_path: str | None = None
    snapshot_dir: Path = Path("data/passive-sync/snapshots")
    recent_days: int = 400
    max_observations: int = 20000
    min_interval_seconds: float = 60.0
    max_interval_seconds: float = 900.0
    idle_interval_seconds: float = 300.0
    cpu_threshold_percent: float = 85.0
    listen_enabled: bool = True
    #: V4.5.3-R1：存档变化时同步 ``transfer_man`` 历史账本（只读）。
    ledger_sync_enabled: bool = True

    @classmethod
    def from_env(cls) -> "BackgroundSyncConfig":
        import os

        def _float(name: str, default: float) -> float:
            try:
                return float(os.environ.get(name, default))
            except (TypeError, ValueError):
                return default

        return cls(
            active_save_path=os.environ.get("SCOUTMIND_ACTIVE_SAVE") or None,
            snapshot_dir=Path(os.environ.get("SCOUTMIND_PASSIVE_SNAPSHOT_DIR", "data/passive-sync/snapshots")),
            recent_days=int(_float("SCOUTMIND_PASSIVE_RECENT_DAYS", 400)),
            min_interval_seconds=_float("SCOUTMIND_PASSIVE_MIN_INTERVAL", 60.0),
            max_interval_seconds=_float("SCOUTMIND_PASSIVE_MAX_INTERVAL", 900.0),
            idle_interval_seconds=_float("SCOUTMIND_PASSIVE_IDLE_INTERVAL", 300.0),
            cpu_threshold_percent=_float("SCOUTMIND_PASSIVE_CPU_THRESHOLD", 85.0),
        )


@dataclass
class TickOutcome:
    phase: str
    identity_status: str
    read_performed: bool = False
    capture: dict[str, int] = field(default_factory=dict)
    learning: dict[str, Any] | None = None
    next_interval_seconds: float = 120.0
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "phase": self.phase,
            "identity_status": self.identity_status,
            "read_performed": self.read_performed,
            "capture": self.capture,
            "learning": self.learning,
            "next_interval_seconds": self.next_interval_seconds,
            "notes": list(self.notes),
        }


class BackgroundTransferIntelligenceEngine:
    """一个进程内可复用的同步引擎。``tick()`` 是唯一入口，可被线程或定时任务调用。"""

    def __init__(
        self,
        db: Session,
        *,
        config: BackgroundSyncConfig | None = None,
        discovery_factory: Callable[..., Any] | None = None,
        snapshot_service_factory: Callable[[Path], Any] | None = None,
        facts_reader: Callable[..., SaveFacts] | None = None,
        process_lister: Callable[[], list[dict[str, Any]]] | None = None,
        cpu_tracker: Any | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        currency_monitor: Any | None = None,
    ) -> None:
        self.db = db
        self.config = config or BackgroundSyncConfig.from_env()
        self._discovery_factory = discovery_factory or (
            lambda: SaveDiscoveryService(include_content_hash=False, probe_metadata=True)
        )
        self._snapshot_service_factory = snapshot_service_factory or (
            lambda path: SaveSnapshotService(path, stability_seconds=2.0, max_attempts=3)
        )
        self._facts_reader = facts_reader or read_save_facts
        self._process_lister = process_lister or identity_probe.find_game_processes
        self._cpu = cpu_tracker or identity_probe.CpuRateTracker()
        self._monotonic = monotonic
        self._currency_monitor = currency_monitor or get_currency_monitor()

    # ------------------------------------------------------------------ tick
    def tick(self) -> dict[str, Any]:
        started = self._monotonic()
        notes: list[str] = []
        # 低频轮询游戏内货币偏好：只读文件，不干扰游戏；仅记录变化，稍后按存档应用。
        currency_poll: dict[str, Any] | None = None
        try:
            currency_poll = self._currency_monitor.poll()
            if currency_poll.get("changed"):
                notes.append(
                    "检测到 FM27 货币偏好变化："
                    f"selected_currency_index={currency_poll.get('selected_currency_index')}"
                )
        except Exception as exc:  # noqa: BLE001 - 监测失败不能影响同步
            notes.append(f"货币偏好监测失败：{type(exc).__name__}: {exc}")
            currency_poll = {"changed": False}
        processes = self._process_lister()
        game_running = bool(processes)
        pid = processes[0]["pid"] if processes else None

        if not game_running:
            self._set_global_phase(WAITING_FOR_GAME, "未检测到 FM27 进程")
            return {
                "phase": WAITING_FOR_GAME,
                "game_running": False,
                "identity_status": "UNAVAILABLE",
                "notes": ["FM27 未运行；保留检查点，等待游戏启动"],
                "tick_seconds": round(self._monotonic() - started, 3),
            }

        cpu_rate = self._cpu.rate(pid) if pid is not None else None
        if cpu_rate is not None and cpu_rate > self.config.cpu_threshold_percent:
            notes.append(f"游戏 CPU {cpu_rate}% 超过阈值，本轮跳过重读取")
            self._set_global_phase(THROTTLED, f"游戏负载较高（{cpu_rate}%）")
            return {
                "phase": THROTTLED,
                "game_running": True,
                "game_pid": pid,
                "cpu_percent": cpu_rate,
                "identity_status": "UNCHANGED",
                "notes": notes,
                "tick_seconds": round(self._monotonic() - started, 3),
            }

        try:
            discovery = self._discovery_factory().discover()
        except Exception as exc:  # noqa: BLE001 - 发现失败不能杀死后台线程
            notes.append(f"存档发现失败：{type(exc).__name__}: {exc}")
            self._set_global_phase(ERROR, notes[-1])
            return {
                "phase": ERROR,
                "game_running": True,
                "game_pid": pid,
                "identity_status": "UNKNOWN",
                "notes": notes,
                "tick_seconds": round(self._monotonic() - started, 3),
            }

        selected, identity_status, identity_reasons = self._select_candidate(discovery, notes)
        if selected is None:
            self._set_global_phase(IDENTITY_AMBIGUOUS, "无法确认当前存档")
            return {
                "phase": IDENTITY_AMBIGUOUS,
                "game_running": True,
                "game_pid": pid,
                "cpu_percent": cpu_rate,
                "identity_status": identity_status,
                "identity_reasons": identity_reasons,
                "notes": notes,
                "tick_seconds": round(self._monotonic() - started, 3),
            }

        file_key = identity_probe.file_fingerprint(
            str(selected.path), selected.size_bytes, selected.modified_at.timestamp()
        )
        state = self._load_state(selected, file_key, identity_status)
        can_write = identity_status == "VERIFIED"
        if not can_write:
            notes.append("身份未验证：只做只读诊断，不写入活动事实库")

        checkpoint = _loads(state.checkpoint_json)
        unchanged = checkpoint.get("file_key") == file_key
        if unchanged:
            outcome = TickOutcome(
                phase=MONITORING,
                identity_status=identity_status,
                read_performed=False,
                next_interval_seconds=self.config.max_interval_seconds,
            )
            notes.append("存档文件未变化：跳过重读取，仅保持监控")
            learning = None
            if can_write:
                try:
                    learning = bridge_verified_events(
                        self.db, fm_save_id=state.fm_save_id, game_date=state.game_date
                    )
                except Exception as exc:  # noqa: BLE001
                    notes.append(f"学习桥失败：{type(exc).__name__}: {exc}")
            self._persist_tick(state, outcome, notes, learning, cpu_rate)
            payload = self._status_payload(state, game_running, pid, cpu_rate, notes)
            payload["tick_seconds"] = round(self._monotonic() - started, 3)
            return payload

        # ---- 需要读取：先生成安全快照，再解析
        try:
            snapshot = self._snapshot_service_factory(self.config.snapshot_dir).create_snapshot(
                selected.path, reason="v4.5.3-passive-sync"
            )
        except Exception as exc:  # noqa: BLE001
            self._record_failure(state, f"快照失败：{type(exc).__name__}: {exc}", notes)
            payload = self._status_payload(state, game_running, pid, cpu_rate, notes)
            payload["tick_seconds"] = round(self._monotonic() - started, 3)
            return payload
        if not snapshot.verified:
            self._record_failure(state, "快照未通过一致性校验，拒绝读取", notes)
            payload = self._status_payload(state, game_running, pid, cpu_rate, notes)
            payload["tick_seconds"] = round(self._monotonic() - started, 3)
            return payload

        read_started = self._monotonic()
        try:
            facts = self._facts_reader(
                Path(snapshot.snapshot_path),
                recent_days=self.config.recent_days,
                max_observations=self.config.max_observations,
            )
        except Exception as exc:  # noqa: BLE001
            self._record_failure(state, f"读取失败：{type(exc).__name__}: {exc}", notes)
            payload = self._status_payload(state, game_running, pid, cpu_rate, notes)
            payload["tick_seconds"] = round(self._monotonic() - started, 3)
            return payload
        read_seconds = round(self._monotonic() - read_started, 2)

        capture: dict[str, int] = {}
        learning: dict[str, Any] | None = None
        payload_extra: dict[str, Any] = {}
        if can_write:
            save = self._ensure_save(facts, selected, state.save_scope_key)
            state.fm_save_id = save.id
            state.game_build = facts.game_build
            state.game_date = facts.game_date
            currency_apply = self._apply_currency_preference(save)
            if currency_apply.get("applied"):
                notes.append(
                    f"游戏内货币已识别为 {currency_apply.get('currency')}（构建匹配的校准）"
                )
            elif currency_apply.get("reason"):
                notes.append(f"货币偏好未应用：{currency_apply['reason']}")
            capture_result = GlobalTransferEventCaptureEngine(self.db).capture(
                fm_save_id=save.id,
                scope_key=state.save_scope_key,
                observations=facts.observations,
            )
            capture = capture_result.to_dict()
            self.db.flush()
            self._upsert_club_catalog(save.id, facts)
            ledger = self._sync_transfer_ledger(
                Path(snapshot.snapshot_path),
                save.id,
                state.save_scope_key,
                notes,
                save_name=save.name,
                country=country_for_nation_id(facts.managed_club_nation_id),
            )
            # 账本同步必须先落库，再做学习桥；否则本轮新增真实交易要等下一次 tick 才学习。
            learning = bridge_verified_events(self.db, fm_save_id=save.id, game_date=facts.game_date)
            windows = self._refresh_transfer_windows(
                save.id,
                facts.game_date,
                notes,
                country=country_for_nation_id(facts.managed_club_nation_id),
            )
            if ledger is not None:
                payload_extra = {"ledger": ledger, "currency": currency_apply, "windows": windows}
            else:
                payload_extra = {"currency": currency_apply, "windows": windows}
            self._record_source_health(
                save.id,
                "fmsave",
                ok=True,
                latency_ms=int(read_seconds * 1000),
                payload=facts.stats,
            )
        else:
            notes.append("只读诊断完成：识别到 %d 条观测（未写入）" % len(facts.observations))

        state.checkpoint_json = json.dumps(
            {
                "file_key": file_key,
                "fingerprint": facts.fingerprint,
                "snapshot_sha256": snapshot.sha256,
                "game_date": facts.game_date.isoformat() if facts.game_date else None,
                "observations": len(facts.observations),
                "stats": facts.stats,
                "read_seconds": read_seconds,
            },
            ensure_ascii=False,
        )
        outcome = TickOutcome(
            phase=SYNCING,
            identity_status=identity_status,
            read_performed=True,
            capture=capture,
            learning=learning,
            next_interval_seconds=self.config.min_interval_seconds,
        )
        self._persist_tick(state, outcome, notes, learning, cpu_rate)
        payload = self._status_payload(state, game_running, pid, cpu_rate, notes)
        payload["capture"] = capture
        payload["read_seconds"] = read_seconds
        payload.update(payload_extra)
        payload["tick_seconds"] = round(self._monotonic() - started, 3)
        return payload

    # ------------------------------------------------------------------ 身份
    def _select_candidate(self, discovery: Any, notes: list[str]) -> tuple[Any, str, list[str]]:
        reasons: list[str] = []
        if self.config.active_save_path:
            target = Path(self.config.active_save_path)
            match = next(
                (item for item in discovery.candidates if item.path.resolve() == target.resolve()),
                None,
            )
            if match is not None:
                reasons.append("用户显式指定的活动存档（SCOUTMIND_ACTIVE_SAVE）")
                return match, "VERIFIED", reasons
            notes.append("配置的活动存档不在自动发现列表中，改为自动判定")

        binding = RuntimeSaveMatcher().match(
            discovery,
            RuntimeSessionIdentity(available=False, source="none", observed_at=datetime.now(timezone.utc)),
        )
        reasons.extend(binding.reasons)
        if binding.status == "VERIFIED" and binding.selected is not None:
            return binding.selected.candidate, "VERIFIED", reasons
        loadable = [item for item in discovery.candidates if not item.is_rolling_backup]
        if len(loadable) == 1:
            reasons.append("唯一可加载存档：允许作为当前存档，但标记为单一候选")
            return loadable[0], "VERIFIED", reasons
        reasons.append(f"存在 {len(loadable)} 个可加载存档且缺少运行时证据：状态 AMBIGUOUS")
        return None, "AMBIGUOUS", reasons

    # ------------------------------------------------------------------ 状态
    def _load_state(self, candidate: Any, file_key: str, identity_status: str) -> PassiveSyncState:
        scope_key = _scope_key(candidate.path, candidate.save_name)
        state = self.db.scalar(
            select(PassiveSyncState).where(PassiveSyncState.save_scope_key == scope_key)
        )
        if state is None:
            state = PassiveSyncState(
                save_scope_key=scope_key,
                file_key=file_key,
                identity_status=identity_status,
                phase=MONITORING,
                enabled=True,
                checkpoint_json="{}",
                metrics_json="{}",
                notes_json="[]",
            )
            self.db.add(state)
            self.db.flush()
        state.identity_status = identity_status
        state.file_key = file_key
        return state

    def _ensure_save(self, facts: SaveFacts, candidate: Any, scope_key: str) -> FmSave:
        name = facts.save_name or candidate.save_name or Path(str(candidate.path)).stem
        return ensure_save_for_scope(
            self.db, name=name, scope_key=scope_key, game_build=facts.game_build
        )

    def _sync_transfer_ledger(
        self,
        snapshot_path: Path,
        fm_save_id: int,
        save_scope_key: str,
        notes: list[str],
        *,
        save_name: str | None = None,
        country: str | None = None,
    ) -> dict[str, Any] | None:
        """V4.5.3-R1：把 ``transfer_man`` 原始账本同步进事实库。

        失败只记录 note，绝不中断被动同步，也不操作游戏界面。
        """

        if not self.config.ledger_sync_enabled:
            return None
        try:
            from ..transfer_ledger.sync import PassiveTransferSyncSupervisor

            outcome = PassiveTransferSyncSupervisor(self.db).sync(
                snapshot_path,
                save_scope_key=save_scope_key,
                save_name=save_name,
                country=country,
            )
            if outcome.status != "OK":
                notes.append(f"转会账本同步未完成：{outcome.status}")
            else:
                notes.append(
                    "转会账本：新增 %d 条，已存在 %d 条，条款 %d 条"
                    % (
                        outcome.counts.get("created", 0),
                        outcome.counts.get("existing", 0),
                        outcome.counts.get("clauses", 0),
                    )
                )
            return outcome.to_dict()
        except Exception as exc:  # noqa: BLE001 - 账本失败不能杀死后台线程
            notes.append(f"转会账本同步失败：{type(exc).__name__}: {exc}")
            return None

    def _refresh_transfer_windows(
        self,
        fm_save_id: int,
        game_date: Any,
        notes: list[str],
        *,
        country: str | None = None,
    ) -> dict[str, Any]:
        """账本同步后自动建立最近已结束的夏窗/冬窗并记录每存档初始化状态。

        只读存档日期本身就是可信来源，因此显式 ``trusted_game_date=True``；
        已 COMPLETED 的窗口不再重新进入扫描状态。
        """
        if game_date is None:
            return {"status": "SKIPPED", "reason": "存档未提供游戏日期"}
        try:
            from .. import market_coverage, market_initialization, transfer_windows

            selection = transfer_windows.select_historical_windows(
                fm_save_id, game_date, country=country
            )
            windows = transfer_windows.ensure_learning_windows(
                self.db,
                fm_save_id,
                game_date,
                country=country,
                trusted_game_date=True,
            )
            states: list[dict[str, Any]] = []
            for window in windows:
                if window.scan_status != market_coverage.SCAN_COMPLETED:
                    market_coverage.transition_scan_state(window, market_coverage.SCAN_QUEUED)
                    market_coverage.transition_scan_state(window, market_coverage.SCAN_SCANNING)
                    counts = transfer_windows.recompute_coverage(self.db, fm_save_id, window)
                    market_coverage.transition_scan_state(window, market_coverage.SCAN_PARTIAL)
                else:
                    counts = transfer_windows.recompute_coverage(self.db, fm_save_id, window)
                states.append(
                    {
                        "id": window.id,
                        "season_id": window.season_id,
                        "window_type": window.window_type,
                        "start_date": window.start_date.isoformat() if window.start_date else None,
                        "end_date": window.end_date.isoformat() if window.end_date else None,
                        "scan_status": window.scan_status,
                        "captured": counts["captured"],
                        "verified": counts["verified"],
                        "auto_captured": counts["auto_captured"],
                    }
                )
            initialization = market_initialization.record_passive_window_state(
                self.db,
                fm_save_id,
                windows,
                game_date=game_date,
                source="passive_sync",
                selection=selection,
            )
            notes.append(
                "历史窗口：%s；初始化状态 %s"
                % (" / ".join(f"{s['window_type']} {s['start_date']}→{s['end_date']}" for s in states), initialization["status"])
            )
            return {"status": initialization["status"], "windows": states, "initialization": initialization}
        except Exception as exc:  # noqa: BLE001 - 窗口状态不能阻断游戏数据同步
            notes.append(f"历史窗口刷新失败：{type(exc).__name__}: {exc}")
            return {"status": "FAILED", "reason": f"{type(exc).__name__}: {exc}"}

    def _upsert_club_catalog(self, fm_save_id: int, facts: SaveFacts) -> None:
        """把 fmsave 的俱乐部目录写入 ``clubs``（按 uid 去重，不覆盖已有名称）。

        只补齐缺失项，避免每次同步都全量 UPDATE 30k 行。
        """
        existing = {
            str(uid)
            for uid in self.db.scalars(select(Club.uid).where(Club.fm_save_id == fm_save_id))
        }
        missing = [(uid, name) for uid, name in facts.clubs.items() if uid not in existing]
        if not missing:
            return
        user_club_uids = set(facts.managed_club_uids)
        for uid, name in missing[:50000]:
            self.db.add(
                Club(
                    fm_save_id=fm_save_id,
                    uid=uid,
                    name=name or uid,
                    is_user_club=uid in user_club_uids,
                    source="passive_sync",
                    confidence=1.0,
                    external_ids_json="{}",
                )
            )
        self.db.flush()

    def _record_source_health(
        self,
        fm_save_id: int,
        source_type: str,
        *,
        ok: bool,
        latency_ms: int | None = None,
        payload: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        row = self.db.scalar(
            select(DataSourceHealth).where(
                DataSourceHealth.fm_save_id == fm_save_id,
                DataSourceHealth.source_type == source_type,
            )
        )
        if row is None:
            row = DataSourceHealth(fm_save_id=fm_save_id, source_type=source_type, payload_json="{}")
            self.db.add(row)
        capability = SOURCE_CAPABILITIES.get(source_type, {})
        row.capability_status = _capability_label(capability)
        if ok:
            row.status = "OK"
            row.last_ok_at = utcnow()
            row.consecutive_failures = 0
            row.latency_ms = latency_ms
            if payload:
                row.payload_json = json.dumps(payload, ensure_ascii=False, default=str)
        else:
            row.status = "DEGRADED"
            row.last_error_at = utcnow()
            row.last_error = (error or "unknown")[:500]
            row.consecutive_failures = int(row.consecutive_failures or 0) + 1
        self.db.flush()

    def _record_failure(self, state: PassiveSyncState, message: str, notes: list[str]) -> None:
        notes.append(message)
        state.consecutive_failures = int(state.consecutive_failures or 0) + 1
        state.last_error = message[:500]
        state.phase = ERROR
        state.last_tick_at = utcnow()
        try:
            self.db.commit()
        except Exception:  # noqa: BLE001 - 记录失败本身不能抛出新异常
            self.db.rollback()

    def _persist_tick(
        self,
        state: PassiveSyncState,
        outcome: TickOutcome,
        notes: list[str],
        learning: dict[str, Any] | None,
        cpu_rate: float | None,
    ) -> None:
        if state.phase == ERROR and outcome.read_performed is False and notes:
            # 失败已由 _record_failure 记录；这里只补充指标，不覆盖错误原因。
            pass
        else:
            state.phase = outcome.phase
            state.last_error = None
            state.consecutive_failures = 0
        state.last_tick_at = utcnow()
        state.last_success_at = utcnow()
        metrics = _loads(state.metrics_json)
        metrics.update(
            {
                "engine_version": ENGINE_VERSION,
                "cpu_percent": cpu_rate,
                "read_performed": outcome.read_performed,
                "capture": outcome.capture,
                "learning": learning,
                "next_interval_seconds": outcome.next_interval_seconds,
            }
        )
        state.metrics_json = json.dumps(metrics, ensure_ascii=False, default=str)
        notes_payload = _loads_list(state.notes_json)
        notes_payload.extend(notes)
        state.notes_json = json.dumps(notes_payload[-50:], ensure_ascii=False)
        self.db.commit()

    def _set_global_phase(self, phase: str, message: str) -> None:
        """游戏未运行时的最小状态：不写存档作用域数据，只记录诊断。"""
        self.db.rollback()
        state = self.db.scalar(select(PassiveSyncState).order_by(PassiveSyncState.updated_at.desc()))
        if state is None:
            return
        state.phase = phase
        state.last_tick_at = utcnow()
        notes = _loads_list(state.notes_json)
        notes.append(message)
        state.notes_json = json.dumps(notes[-50:], ensure_ascii=False)
        try:
            self.db.commit()
        except Exception:  # noqa: BLE001
            self.db.rollback()

    # ------------------------------------------------------------------ 状态面板
    def _apply_currency_preference(self, save: FmSave) -> dict[str, Any]:
        """按存档作用域应用已验证的游戏内货币偏好；任何异常都只记录不抛出。"""
        try:
            return self._currency_monitor.apply_to_save(self.db, save)
        except Exception as exc:  # noqa: BLE001
            return {
                "applied": False,
                "reason": f"货币偏好应用失败：{type(exc).__name__}: {exc}",
            }

    def _status_payload(
        self,
        state: PassiveSyncState,
        game_running: bool,
        pid: int | None,
        cpu_rate: float | None,
        notes: list[str],
    ) -> dict[str, Any]:
        checkpoint = _loads(state.checkpoint_json)
        save_id = state.fm_save_id
        counts = self._counts(save_id)
        sources = []
        if save_id:
            for row in self.db.scalars(
                select(DataSourceHealth).where(DataSourceHealth.fm_save_id == save_id)
            ):
                sources.append(
                    {
                        "source_type": row.source_type,
                        "status": row.status,
                        "capability_status": row.capability_status,
                        "latency_ms": row.latency_ms,
                        "last_ok_at": row.last_ok_at.isoformat() if row.last_ok_at else None,
                        "last_error": row.last_error,
                        "consecutive_failures": row.consecutive_failures,
                    }
                )
        return {
            "engine_version": ENGINE_VERSION,
            "phase": state.phase,
            "enabled": state.enabled,
            "game_running": game_running,
            "game_pid": pid,
            "cpu_percent": cpu_rate,
            "identity_status": state.identity_status,
            "save_scope_key": state.save_scope_key,
            "save_id": save_id,
            "game_build": state.game_build,
            "game_date": state.game_date.isoformat() if state.game_date else None,
            "last_tick_at": state.last_tick_at.isoformat() if state.last_tick_at else None,
            "last_success_at": state.last_success_at.isoformat() if state.last_success_at else None,
            "last_error": state.last_error,
            "consecutive_failures": state.consecutive_failures,
            "checkpoint": {
                "snapshot_sha256": checkpoint.get("snapshot_sha256"),
                "observations": checkpoint.get("observations"),
                "read_seconds": checkpoint.get("read_seconds"),
                "stats": checkpoint.get("stats"),
            },
            "counts": counts,
            "sources": sources,
            "notes": notes,
            "currency_preference": self._currency_monitor.snapshot(),
            "metrics": _loads(state.metrics_json),
        }

    def _counts(self, save_id: int | None) -> dict[str, Any]:
        if not save_id:
            return {
                "clubs_in_database": 0,
                "events_total": 0,
                "events_verified": 0,
                "events_pending": 0,
                "events_completed": 0,
                "learned_transfers": 0,
                "learning_events": 0,
            }
        events_total = self.db.scalar(
            select(func.count(GlobalTransferEvent.id)).where(GlobalTransferEvent.fm_save_id == save_id)
        )
        verified = self.db.scalar(
            select(func.count(GlobalTransferEvent.id)).where(
                GlobalTransferEvent.fm_save_id == save_id,
                GlobalTransferEvent.verification_status == "VERIFIED",
            )
        )
        completed = self.db.scalar(
            select(func.count(GlobalTransferEvent.id)).where(
                GlobalTransferEvent.fm_save_id == save_id,
                GlobalTransferEvent.transaction_status.in_(("COMPLETED", "LOANED")),
            )
        )
        learned = self.db.scalar(
            select(func.count(Transfer.id)).where(
                Transfer.fm_save_id == save_id, Transfer.source == "passive_sync"
            )
        )
        learning_events = self.db.scalar(
            select(func.count(TransferLearningEvent.id)).where(
                TransferLearningEvent.fm_save_id == save_id,
                TransferLearningEvent.learning_eligible.is_(True),
            )
        )
        clubs = self.db.scalar(select(func.count(Club.id)).where(Club.fm_save_id == save_id))
        return {
            "clubs_in_database": int(clubs or 0),
            "events_total": int(events_total or 0),
            "events_verified": int(verified or 0),
            "events_completed_or_loaned": int(completed or 0),
            "events_pending": int((events_total or 0) - (completed or 0)),
            "learned_transfers": int(learned or 0),
            "learning_events": int(learning_events or 0),
        }


def ensure_save_for_scope(
    db: Session, *, name: str, scope_key: str, game_build: str | None
) -> FmSave:
    """按“存档作用域”解析 ``FmSave``，避免同名存档被合并。

    旧实现只按 ``name`` 查找，两个不同目录下的同名存档会共用一条 ``fm_saves``，
    导致转会账本、条款、学习数据跨存档污染（违反任务书 §4.3）。

    规则：

    1. 作用域已绑定 ``fm_save_id`` → 永远使用该存档（路径/名称变化不串档）；
    2. 首次绑定且同名存档已被**其他作用域**占用 → 使用确定性后缀
       ``名称 #<scope 前 8 位>`` 新建独立存档；
    3. 否则沿用同名存档。
    """
    user = db.scalar(select(User).where(User.username == "local"))
    if user is None:
        user = User(username="local", display_name="本地用户")
        db.add(user)
        db.flush()

    state = db.scalar(
        select(PassiveSyncState).where(PassiveSyncState.save_scope_key == scope_key)
    )
    if state is not None and state.fm_save_id:
        bound = db.get(FmSave, int(state.fm_save_id))
        if bound is not None:
            if game_build and bound.game_build != game_build:
                bound.game_build = game_build
            return bound

    resolved_name = name
    save = db.scalar(
        select(FmSave).where(FmSave.user_id == user.id, FmSave.name == resolved_name)
    )
    if save is not None:
        conflict = db.scalar(
            select(PassiveSyncState.id).where(
                PassiveSyncState.fm_save_id == save.id,
                PassiveSyncState.save_scope_key != scope_key,
            )
        )
        if conflict is not None:
            suffix = " #" + scope_key.rsplit(":", 1)[-1][:8]
            resolved_name = name[: max(1, 128 - len(suffix))] + suffix
            save = db.scalar(
                select(FmSave).where(
                    FmSave.user_id == user.id, FmSave.name == resolved_name
                )
            )
    if save is None:
        # 同一用户只允许一条活动存档；否则读取器会把新存档的扫描结果写进旧存档。
        for other in db.scalars(select(FmSave).where(FmSave.user_id == user.id)):
            other.is_active = False
        save = FmSave(
            user_id=user.id,
            name=resolved_name,
            game_version="FM27",
            game_build=game_build,
            is_active=True,
        )
        db.add(save)
        db.flush()
    else:
        save.game_build = game_build or save.game_build
    return save


def _scope_key(path: Any, save_name: str | None) -> str:
    import hashlib
    import os

    name = (save_name or "").strip().lower()
    basis = f"{os.path.normcase(str(path))}|{name}"
    return "sb:v1:" + hashlib.sha256(basis.encode("utf-8")).hexdigest()[:40]


def save_scope_key_for(path: Any, save_name: str | None) -> str:
    """公开的存档作用域键；初始化与后台同步必须使用同一口径。"""
    return _scope_key(path, save_name)


def _loads(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else {}
    except json.JSONDecodeError:
        return {}


def _loads_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        value = json.loads(raw)
        return [str(item) for item in value] if isinstance(value, list) else []
    except json.JSONDecodeError:
        return []


def _capability_label(capability: dict[str, str]) -> str:
    if not capability:
        return "UNVERIFIED"
    if "BLOCKED" in capability.values():
        return "BLOCKED"
    if "UNSUPPORTED" in capability.values():
        return "PARTIALLY_VERIFIED"
    if all(value == "VERIFIED" for value in capability.values()):
        return "VERIFIED"
    return "PARTIALLY_VERIFIED"
