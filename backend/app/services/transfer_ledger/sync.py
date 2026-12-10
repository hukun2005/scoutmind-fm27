"""被动式账本同步：只读存档 → 增量验证 → 幂等入库 → AI 学习。

禁止事项（任务书 §8）：

* 不切换游戏页面、不点击鼠标、不按键、不抢焦点；
* 不修改游戏内存、不修改存档；
* 身份不明时不写活动事实库；
* 重复扫描必须幂等。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import PassiveSyncState
from ...utils import utcnow
from ..fm27_transfer_forensics.runtime_memory_inspector import inspect_runtime_memory
from .clause_learning import LedgerBehaviorLearningEngine
from .coverage import SelectedLeagueTransferCoverageAuditor
from .extractor import ExtractionResult, extract_from_save
from .repository import TransferLedgerRepository


def _checkpoint_date(raw: object) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(str(raw)[:10])
    except ValueError:
        return None


class PassiveTransferRuntimeReader:
    """只读读取一个存档快照/文件。"""

    def read(self, save_path: str | Path) -> ExtractionResult:
        return extract_from_save(save_path)


class TransferMemoryChangeDetector:
    """运行时内存能力探测；当前无验证偏移时明确 BLOCKED。"""

    def inspect(self, build: str | None) -> dict[str, object]:
        return inspect_runtime_memory(build)


class TransferCheckpointManager:
    """复用 ``passive_sync_states`` 的 JSON 命名空间，不新增游标表。"""

    KEY = "transfer_ledger"

    def load(self, db: Session, save_scope_key: str) -> dict[str, object]:
        state = db.scalar(
            select(PassiveSyncState).where(PassiveSyncState.save_scope_key == save_scope_key)
        )
        if state is None:
            return {}
        payload = json.loads(state.checkpoint_json or "{}")
        return payload.get(self.KEY, {})

    def save(
        self,
        db: Session,
        *,
        save_scope_key: str,
        fm_save_id: int,
        payload: dict[str, object],
    ) -> None:
        state = db.scalar(
            select(PassiveSyncState).where(PassiveSyncState.save_scope_key == save_scope_key)
        )
        if state is None:
            state = PassiveSyncState(save_scope_key=save_scope_key, enabled=True)
            db.add(state)
        checkpoint = json.loads(state.checkpoint_json or "{}")
        checkpoint[self.KEY] = payload
        state.checkpoint_json = json.dumps(checkpoint, ensure_ascii=False, default=str)
        state.fm_save_id = fm_save_id
        db.flush()


class TransferIncrementalSyncEngine:
    """只写入尚未入库的原始记录；重复扫描返回 0 新增。"""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repository = TransferLedgerRepository(db)

    def apply(
        self,
        fm_save_id: int,
        result: ExtractionResult,
        *,
        game_date: date | None,
        schema: int | None,
    ) -> dict[str, int]:
        self.repository.identity_linked_count = 0
        self.repository.identity_created_count = 0
        self.repository.identity_club_bound_count = 0
        existing = self.repository._existing_source_ids(
            fm_save_id, (record.source_record_id for record in result.records)
        )
        created = 0
        updated = 0
        clauses = 0
        installments = 0
        identity_collisions = 0
        # 同一批内可能有两笔不同原始行生成相同 source_record_id
        # （同球员/同双方/同日/同费用/同类型）。它们不是同一笔交易，
        # 必须派生区分 ID，禁止静默合并覆盖。
        seen_rows: dict[str, str] = {}
        for record in result.records:
            row_sha = str(record.raw_payload.get("row_sha256") or "")
            previous_sha = seen_rows.get(record.source_record_id)
            if previous_sha is not None and row_sha and previous_sha != row_sha:
                identity_collisions += 1
                base_id = record.source_record_id
                candidate = f"{base_id}-r{row_sha[:8]}"
                serial = 1
                while candidate in seen_rows and seen_rows[candidate] != row_sha:
                    serial += 1
                    candidate = f"{base_id}-r{row_sha[:8]}-{serial}"
                # 条款/分期的 dedupe_key 由 source_record_id 派生，必须同步改写，
                # 否则两笔不同交易的同类型条款仍会互相覆盖。
                record.source_record_id = candidate
                record.clauses = [
                    replace(item, dedupe_key=item.dedupe_key.replace(base_id, candidate, 1))
                    for item in record.clauses
                ]
                record.installments = [
                    replace(item, dedupe_key=item.dedupe_key.replace(base_id, candidate, 1))
                    for item in record.installments
                ]
            seen_rows[record.source_record_id] = row_sha
            if record.source_record_id in existing:
                updated += 1
                transfer, _ = self.repository.upsert_record(
                    fm_save_id, record, game_date=game_date, schema=schema
                )
            else:
                transfer, was_created = self.repository.upsert_record(
                    fm_save_id, record, game_date=game_date, schema=schema
                )
                created += 1 if was_created else 0
            clauses += self.repository.upsert_clauses(fm_save_id, transfer, record)
            installments += self.repository.upsert_installments(fm_save_id, transfer, record)
        return {
            "created": created,
            "existing": updated,
            "clauses": clauses,
            "installments": installments,
            "identity_collisions": identity_collisions,
            "identity_linked": self.repository.identity_linked_count,
            "identity_created": self.repository.identity_created_count,
            "identity_club_bound": self.repository.identity_club_bound_count,
        }


@dataclass
class LedgerSyncOutcome:
    status: str
    run_key: str
    save_id: int | None = None
    gate_state: str = "UNKNOWN"
    counts: dict[str, int] = field(default_factory=dict)
    coverage: dict[str, object] = field(default_factory=dict)
    learning: dict[str, object] | None = None
    memory: dict[str, object] | None = None
    currency: dict[str, object] | None = None
    game_date: date | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "run_key": self.run_key,
            "save_id": self.save_id,
            "gate_state": self.gate_state,
            "counts": self.counts,
            "coverage": self.coverage,
            "learning": self.learning,
            "memory": self.memory,
            "currency": self.currency,
            "game_date": self.game_date.isoformat() if self.game_date else None,
            "notes": list(self.notes),
        }


class PassiveTransferSyncSupervisor:
    """一次完整同步的安全编排。"""

    def __init__(self, db: Session, *, nation_ids: tuple[int, ...] | None = None) -> None:
        self.db = db
        self.reader = PassiveTransferRuntimeReader()
        self.incremental = TransferIncrementalSyncEngine(db)
        self.checkpoints = TransferCheckpointManager()
        self.memory = TransferMemoryChangeDetector()
        self.auditor = SelectedLeagueTransferCoverageAuditor(nation_ids=nation_ids)
        self.last_registration_error: str | None = None
        self.last_raw_observation_counts: dict[str, object] | None = None

    def _import_registration_history(
        self,
        fm_save_id: int,
        save_path: Path,
        *,
        game_date: date | None,
        country: str | None,
    ) -> dict[str, int] | None:
        """账本不含已结束窗口时，用存档真实加盟日期补齐注册变更（无费用）。"""
        if not game_date or not country:
            return None
        try:
            from ..registration_history import RegistrationWindow, import_registration_history
            from ..transfer_windows import WINDOW_SUMMER, WINDOW_WINTER, select_historical_windows

            selection = select_historical_windows(
                fm_save_id, game_date, country=country
            )
            windows: list[RegistrationWindow] = []
            for key, window_type in (("summer", WINDOW_SUMMER), ("winter", WINDOW_WINTER)):
                entry = selection.get(key) or {}
                if entry.get("status") != "SELECTED":
                    continue
                start = _checkpoint_date(entry.get("start_date"))
                end = _checkpoint_date(entry.get("end_date"))
                if not start or not end:
                    continue
                windows.append(
                    RegistrationWindow(
                        window_type=window_type,
                        season_id=str(entry.get("season_id") or ""),
                        start_date=start,
                        end_date=end,
                    )
                )
            if not windows:
                return None
            return import_registration_history(
                self.db,
                fm_save_id=fm_save_id,
                save_path=save_path,
                windows=windows,
                game_date=game_date,
            )
        except Exception as exc:  # noqa: BLE001 - 补充来源失败不能阻断账本事实
            self.last_registration_error = f"{type(exc).__name__}: {exc}"
            return None

    def _import_historical_transfer_sources(
        self,
        fm_save_id: int,
        save_path: Path,
        *,
        game_date: date | None,
        base_currency: str,
    ) -> dict[str, int] | None:
        """V6.2：导入 fmsave finances() 与 player_season_history()（真实历史事实）。

        两来源均为补充事实、只读、幂等；失败不阻断账本事实入库。
        """
        try:
            from ..historical_transfer_sources import (
                import_club_finance_history,
                import_player_season_history,
            )

            finance = import_club_finance_history(
                self.db,
                fm_save_id=fm_save_id,
                save_path=save_path,
                currency=base_currency,
                game_date=game_date,
            )
            season = import_player_season_history(
                self.db,
                fm_save_id=fm_save_id,
                save_path=save_path,
                game_date=game_date,
            )
            return {
                "finance_created": finance["created"],
                "finance_existing": finance["existing"],
                "season_created": season["created"],
                "season_existing": season["existing"],
            }
        except Exception as exc:  # noqa: BLE001 - 补充来源失败不能阻断账本事实
            self.last_registration_error = f"{type(exc).__name__}: {exc}"
            return None

    def _snapshot_raw_observations(
        self,
        fm_save_id: int,
        result,
        *,
        scope: str,
        save_scope_key: str | None,
    ) -> None:
        """V6.3：把本轮原始交易追加快照到永久账本并刷新采集健康。

        任何失败都只记录、不阻断账本事实入库。
        """
        try:
            from .. import raw_transfer_ledger as raw

            counts = raw.record_observations(
                self.db,
                fm_save_id,
                result.observation_records or result.records,
                save_scope_key=save_scope_key or scope,
                game_version=result.build,
                game_date=result.game_date,
            )
            self.db.flush()
            completed = counts.status_counts.get(raw.STATUS_COMPLETED, 0)
            raw.update_capture_health(
                self.db,
                fm_save_id,
                save_scope_key=save_scope_key or scope,
                current_save_id=save_scope_key or scope,
                discovered_count=counts.total,
                completed_count=completed,
                saved_count=counts.created,
                parse_failed_count=counts.failed,
                incremental_existing_count=counts.existing,
                incremental_isolated_count=counts.isolated,
                incremental_failed_count=counts.failed,
                game_date=result.game_date,
                scan_health=raw.SCAN_HEALTH_OK,
                success=True,
            )
            self.last_raw_observation_counts = counts.to_dict()
        except Exception as exc:  # noqa: BLE001 - 原始账本失败不阻断主流程
            self.last_registration_error = f"raw_observation: {type(exc).__name__}: {exc}"
            try:
                from .. import raw_transfer_ledger as raw

                raw.update_capture_health(
                    self.db,
                    fm_save_id,
                    save_scope_key=save_scope_key or scope,
                    current_save_id=save_scope_key or scope,
                    discovered_count=0,
                    completed_count=0,
                    saved_count=0,
                    scan_health=raw.SCAN_HEALTH_FAILED,
                    error=f"{type(exc).__name__}: {exc}",
                    success=False,
                )
            except Exception:  # noqa: BLE001
                pass

    def _sync_currency(self, fm_save_id: int) -> dict[str, object]:
        """识别存档币种，并在币种可用时自动归一化真实金额。

        存档没有币种字段时保持 UNKNOWN：不做任何 EUR/USD 假设，也不换算。
        """
        try:
            from ..currency import detection
            from ..transfer_integrity import normalize_save_amounts

            detection.detect_save_currency(self.db, fm_save_id)
            profile = detection.resolved_currency(self.db, fm_save_id)
            self.db.flush()
            if not profile.get("currency"):
                return {
                    "profile": profile,
                    "normalization": None,
                    "reason": "存档币种未识别：未做跨币种换算（保持 UNKNOWN）",
                }
            return {
                "profile": profile,
                "normalization": normalize_save_amounts(self.db, fm_save_id),
            }
        except Exception as exc:  # noqa: BLE001 - 货币阶段失败不能阻断账本事实入库
            return {"profile": None, "normalization": None, "error": f"{type(exc).__name__}: {exc}"}

    def sync(
        self,
        save_path: str | Path,
        *,
        save_scope_key: str | None = None,
        save_name: str | None = None,
        country: str | None = None,
        write: bool = True,
        base_currency: str = "GBP",
    ) -> LedgerSyncOutcome:
        path = Path(save_path)
        self.last_raw_observation_counts = None
        stat = path.stat()
        # 毫秒/纳秒级 mtime：秒级精度在同一秒内两次保存且大小相同时会误判“未变化”。
        mtime_ns = int(getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1_000_000_000)))
        scope = save_scope_key or hashlib.sha256(
            f"{path.resolve()}|{stat.st_size}|{mtime_ns}".encode("utf-8")
        ).hexdigest()[:24]
        if write and save_scope_key:
            checkpoint = self.checkpoints.load(self.db, save_scope_key)
            if (
                checkpoint.get("file_size") == stat.st_size
                and int(checkpoint.get("mtime_ns") or 0) == mtime_ns
            ):
                return LedgerSyncOutcome(
                    status="UNCHANGED",
                    run_key=str(checkpoint.get("run_key") or ""),
                    save_id=checkpoint.get("save_id"),
                    gate_state="OPEN",
                    counts=dict(checkpoint.get("counts") or {}),
                    game_date=_checkpoint_date(checkpoint.get("game_date")),
                    notes=["文件大小与修改时间未变化：跳过整份存档解析"],
                )
        result = self.reader.read(path)
        run_key = hashlib.sha256(
            f"{scope}|{result.schema}|{stat.st_size}|{mtime_ns}".encode("utf-8")
        ).hexdigest()[:24]
        outcome = LedgerSyncOutcome(
            status="OK",
            run_key=run_key,
            gate_state=result.gate_state,
            memory=self.memory.inspect(result.build),
            game_date=result.game_date,
        )
        if write and save_scope_key:
            # 同一文件（大小/修改时间/schema 相同）已完成过同步时直接跳过：
            # 重新读取整份存档没有新增事实，只会重复消耗 CPU。
            checkpoint = self.checkpoints.load(self.db, save_scope_key)
            if checkpoint.get("run_key") == run_key:
                outcome.status = "UNCHANGED"
                outcome.counts = dict(checkpoint.get("counts") or {})
                outcome.game_date = _checkpoint_date(checkpoint.get("game_date"))
                outcome.notes.append("文件指纹与上次同步一致：跳过重复读取")
                return outcome
        if result.gate_state != "OPEN":
            outcome.status = "BLOCKED"
            outcome.notes.append(f"版本闸门关闭：{result.gate_reason}")
            outcome.coverage = self.auditor.audit(result)
            return outcome
        if not write:
            outcome.coverage = self.auditor.audit(result)
            outcome.notes.append("dry-run：未写入数据库")
            return outcome

        save = self.incremental.repository.ensure_save(
            save_name or path.stem, game_build=result.build
        )
        outcome.save_id = save.id
        outcome.counts = self.incremental.apply(
            save.id, result, game_date=result.game_date, schema=result.schema
        )
        # V6.3：先把本轮读到的每一笔原始交易（含未完成）追加快照到永久账本，
        # 再更新采集健康状态。这样即使 FM27 之后清空历史窗口，证据也已落库。
        self._snapshot_raw_observations(
            save.id, result, scope=scope, save_scope_key=save_scope_key
        )
        if self.last_raw_observation_counts:
            outcome.counts.update(self.last_raw_observation_counts)
            outcome.notes.append(
                "原始交易永久账本：本轮观测 %d 条（新增快照 %d，已完成 %d 条）"
                % (
                    self.last_raw_observation_counts.get("raw_observation_total", 0),
                    self.last_raw_observation_counts.get("raw_observation_created", 0),
                    self.last_raw_observation_counts.get("raw_observation_status_counts", {}).get(
                        "COMPLETED", 0
                    ),
                )
            )
        registration = self._import_registration_history(
            save.id, path, game_date=result.game_date, country=country
        )
        if registration:
            outcome.counts.update(
                {
                    "registration_created": registration["created"],
                    "registration_existing": registration["existing"],
                    "registration_duplicates": registration["duplicates"],
                }
            )
            outcome.notes.append(
                "历史窗口注册变更：新增 %d 条（部分证据，无费用，不进入金额学习）"
                % registration["created"]
            )
        historical = self._import_historical_transfer_sources(
            save.id, path, game_date=result.game_date, base_currency=base_currency
        )
        if historical:
            outcome.counts.update(historical)
            outcome.notes.append(
                "历史金额/球员流动：俱乐部月度净转会额新增 %d 条、球员赛季俱乐部新增 %d 条"
                "（聚合口径，非逐笔成交价）"
                % (historical["finance_created"], historical["season_created"])
            )
        coverage = self.auditor.audit(result)
        outcome.coverage = coverage
        verified = coverage.get("transfers", {}).get("verified", 0)
        if verified:
            # V6.6：只学习买卖双方交易行为，历史条款 AI 学习已停用。
            outcome.learning = LedgerBehaviorLearningEngine(self.db, save.id).run()
        # 账本交易已经关联真实 PlayerInstance 时，立即驱动既有 AI 学习引擎：
        # 生成学习事件、更新买卖双方画像与俱乐部关系。学习失败不能回滚已入库的事实。
        if outcome.counts.get("identity_linked"):
            try:
                from .. import transfer_learning

                outcome.learning = {
                    **(outcome.learning or {}),
                    "transfer_events": transfer_learning.process_incremental(self.db, save.id),
                }
            except Exception as exc:  # noqa: BLE001 - 学习失败只记录，不阻断账本同步
                outcome.notes.append(f"AI 学习未完成：{type(exc).__name__}: {exc}")
        outcome.currency = self._sync_currency(save.id)
        self.incremental.repository.record_run(
            save.id,
            result,
            run_key=run_key,
            coverage=coverage,
            save_scope_key=scope,
        )
        self.checkpoints.save(
            self.db,
            save_scope_key=scope,
            fm_save_id=save.id,
            payload={
                "run_key": run_key,
                "save_id": save.id,
                "section_schema": result.schema,
                "game_date": str(result.game_date) if result.game_date else None,
                "file_size": stat.st_size,
                "mtime_ns": mtime_ns,
                "mtime": int(stat.st_mtime),
                "counts": outcome.counts,
                "at": utcnow().isoformat(),
            },
        )
        self.db.commit()
        return outcome
