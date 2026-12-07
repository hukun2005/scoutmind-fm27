"""V6.3 永久原始交易观测账本 + 采集健康状态。

设计目标（任务书 §五 / §九）：

* **先捕获、后清空**：FM27 的 ``transfer_man`` 是滚动账本，窗口结束后旧行会被清空。
  本模块在每次同步时把读到的**每一笔原始交易**（含未完成）追加快照到
  ``raw_transfer_observations``，一旦落库就不再依赖 FM27 继续保留该记录。
* **追加式、不可覆盖**：``observation_key`` 由
  ``source_type|source_record_id|transfer_status|raw_payload_hash`` 生成；
  同一状态重复扫描幂等，状态或内容变化产生新快照，历史证据永不丢失。
* **生命周期词汇**：把账本原始状态映射到 V6.3 统一状态（见 :data:`STATUS_MAP`），
  原始状态仍完整保存在 ``raw_payload_json`` 里，映射不覆盖原始事实。
* **健康状态**：每次扫描后更新 ``capture_health``，供界面判断采集是否仍在运行。

本模块只做数据搬运，不访问游戏、不读内存、不修改存档。
"""

from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Iterable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import CaptureHealth, RawTransferObservation
from ..utils import utcnow

SOURCE_TYPE = "fm27_transfer_man"

#: 采集生命周期状态（任务书 §4.3）。
STATUS_DISCOVERED = "DISCOVERED"
STATUS_NEGOTIATING = "NEGOTIATING"
STATUS_AGREED = "AGREED"
STATUS_COMPLETED = "COMPLETED"
STATUS_CANCELLED = "CANCELLED"
STATUS_REJECTED = "REJECTED"
STATUS_EXPIRED = "EXPIRED"
STATUS_UNKNOWN = "UNKNOWN"

LIFECYCLE_STATUSES = frozenset(
    {
        STATUS_DISCOVERED,
        STATUS_NEGOTIATING,
        STATUS_AGREED,
        STATUS_COMPLETED,
        STATUS_CANCELLED,
        STATUS_REJECTED,
        STATUS_EXPIRED,
        STATUS_UNKNOWN,
    }
)

#: 账本原始 ``transaction_status`` → V6.3 生命周期状态。未列出的按 UNKNOWN 处理。
STATUS_MAP: dict[str, str] = {
    "COMPLETED": STATUS_COMPLETED,
    "PENDING": STATUS_NEGOTIATING,
    "NEGOTIATING": STATUS_NEGOTIATING,
    "AGREED": STATUS_AGREED,
    "CANCELLED": STATUS_CANCELLED,
    "REJECTED": STATUS_REJECTED,
    "EXPIRED": STATUS_EXPIRED,
    "UNKNOWN": STATUS_UNKNOWN,
}

SCAN_HEALTH_OK = "OK"
SCAN_HEALTH_STALE = "STALE"
SCAN_HEALTH_FAILED = "FAILED"
SCAN_HEALTH_UNKNOWN = "UNKNOWN"

#: 采集监控整体状态（任务书 §五）。
MONITOR_HEALTHY = "HEALTHY"
MONITOR_DEGRADED = "DEGRADED"
MONITOR_STALE = "STALE"
MONITOR_FAILED = "FAILED"
MONITOR_STOPPED = "STOPPED"
MONITOR_UNKNOWN = "UNKNOWN"

MONITOR_STATUSES = frozenset(
    {
        MONITOR_HEALTHY,
        MONITOR_DEGRADED,
        MONITOR_STALE,
        MONITOR_FAILED,
        MONITOR_STOPPED,
        MONITOR_UNKNOWN,
    }
)

#: 超过该时长没有成功扫描即视为 STALE（游戏可能已关闭或采集服务已停止）。
STALE_AFTER = timedelta(hours=24)

#: 连续失败达到该次数后监控升级为 FAILED。
FAILED_AFTER_CONSECUTIVE = 3


def map_status(raw_status: str | None) -> str:
    if not raw_status:
        return STATUS_UNKNOWN
    return STATUS_MAP.get(str(raw_status).upper(), STATUS_UNKNOWN)


def _sha(*parts: Any, length: int = 40) -> str:
    basis = "|".join("" if part is None else str(part) for part in parts)
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:length]


@dataclass(frozen=True, slots=True)
class ObservationCounts:
    created: int
    existing: int
    total: int
    status_counts: dict[str, int]
    #: 无 source_record_id、被隔离但仍完整保存的原始记录数（V6.4）。
    isolated: int = 0
    #: 单条记录解析/入库失败数（不静默丢弃，计入对账）。
    failed: int = 0
    #: 本轮读取到但缺少稳定 ID 的记录数。
    missing_id: int = 0
    #: 首条失败的原因（诊断用，不静默丢弃失败）。
    first_error: str | None = None

    @property
    def reconciled(self) -> bool:
        """读取数必须等于「新增 + 已存在 + 失败」，否则说明存在无法解释的差额。"""
        return self.total == self.created + self.existing + self.failed

    def to_dict(self) -> dict[str, Any]:
        return {
            "raw_observation_created": self.created,
            "raw_observation_existing": self.existing,
            "raw_observation_total": self.total,
            "raw_observation_isolated": self.isolated,
            "raw_observation_failed": self.failed,
            "raw_observation_missing_id": self.missing_id,
            "raw_observation_reconciled": self.reconciled,
            "raw_observation_first_error": self.first_error,
            "raw_observation_status_counts": dict(self.status_counts),
        }


def _record_evidence(record: Any) -> dict[str, Any]:
    normalized = record.to_dict() if hasattr(record, "to_dict") else {}
    raw_payload = getattr(record, "raw_payload", None) or {}
    return {
        "source_type": SOURCE_TYPE,
        "normalized": normalized,
        "raw_payload": raw_payload,
    }


def record_observations(
    session: Session,
    fm_save_id: int,
    records: Iterable[Any],
    *,
    save_scope_key: str | None = None,
    game_version: str | None = None,
    game_date: date | None = None,
    observed_at: datetime | None = None,
) -> ObservationCounts:
    """把一批原始交易记录追加到永久观测账本（幂等、不可覆盖）。"""
    stamp = observed_at or utcnow()
    existing_keys = set(
        session.execute(
            select(RawTransferObservation.observation_key).where(
                RawTransferObservation.fm_save_id == fm_save_id
            )
        ).scalars()
    )
    created = existing = total = isolated = failed = missing_id = 0
    first_error: str | None = None
    status_counts: dict[str, int] = {}
    pending: list[RawTransferObservation] = []
    from .transfer_ledger.extractor import TRANSFER_PARSER_VERSION

    for record in records:
        total += 1
        try:
            evidence = _record_evidence(record)
            payload_json = json.dumps(evidence, sort_keys=True, ensure_ascii=False, default=str)
            payload_hash = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
            source_record_id = str(getattr(record, "source_record_id", "") or "")
            has_stable_id = bool(source_record_id)
            if not has_stable_id:
                # 不能静默丢弃无 ID 记录：用内容哈希合成稳定 ID 并标记 ISOLATED，
                # 原始证据完整保存，等待后续解析器升级或上游补全 ID 时再归并。
                missing_id += 1
                source_record_id = f"no-id:{payload_hash[:16]}"
            raw_status = str(getattr(record, "transaction_status", "") or "")
            status = map_status(raw_status)
            status_counts[status] = status_counts.get(status, 0) + 1
            observation_key = _sha(SOURCE_TYPE, source_record_id, status, payload_hash, length=48)
            if observation_key in existing_keys:
                existing += 1
                continue
            existing_keys.add(observation_key)
            verification = str(getattr(record, "verification", "UNVERIFIED") or "UNVERIFIED")
            if not has_stable_id:
                verification = "ISOLATED"
            # V6.5.1：无损原始行字节与条款块（Base64），不依赖原始存档即可还原。
            row_bytes = getattr(record, "row_bytes", b"") or b""
            row_b64 = base64.b64encode(row_bytes).decode("ascii") if row_bytes else None
            block_offset = getattr(record, "clause_block_offset", None)
            block_length = getattr(record, "clause_block_length", None)
            block_bytes = b""
            if row_bytes and block_offset is not None and block_length:
                block_bytes = row_bytes[block_offset : block_offset + block_length]
            block_b64 = base64.b64encode(block_bytes).decode("ascii") if block_bytes else None
            parser_version = (
                getattr(record, "parser_version", None) or TRANSFER_PARSER_VERSION
            )
            pending.append(
                RawTransferObservation(
                    fm_save_id=fm_save_id,
                    save_scope_key=save_scope_key,
                    observation_key=observation_key,
                    source_type=SOURCE_TYPE,
                    source_record_id=source_record_id,
                    raw_payload_json=payload_json,
                    raw_payload_hash=payload_hash,
                    observed_at=stamp,
                    game_date=game_date,
                    game_version=game_version,
                    player_uid=_str_or_none(getattr(record, "player_uid", None)),
                    buyer_club_uid=_str_or_none(getattr(record, "buyer_club_uid", None)),
                    seller_club_uid=_str_or_none(getattr(record, "seller_club_uid", None)),
                    transfer_type=_str_or_none(getattr(record, "transfer_type", None)),
                    transfer_status=status,
                    source_confidence=None,
                    verification_status=verification,
                    section_name="transfer_man",
                    row_ordinal=getattr(record, "ordinal", None),
                    row_offset=getattr(record, "row_offset", None),
                    row_length=getattr(record, "row_length", None) or (len(row_bytes) or None),
                    row_bytes_b64=row_b64,
                    row_schema=getattr(record, "row_schema", None),
                    clause_block_b64=block_b64,
                    clause_block_offset=block_offset,
                    clause_block_length=block_length,
                    clause_block_hash=(
                        hashlib.sha256(block_bytes).hexdigest() if block_bytes else None
                    ),
                    parser_version=parser_version,
                )
            )
            created += 1
            if not has_stable_id:
                isolated += 1
            if len(pending) >= 1000:
                session.add_all(pending)
                session.flush()
                pending.clear()
        except Exception as exc:  # noqa: BLE001 - 单条坏记录不得中断整批采集
            failed += 1
            if first_error is None:
                first_error = f"{type(exc).__name__}: {exc}"
            continue
    if pending:
        session.add_all(pending)
        session.flush()
    return ObservationCounts(
        created=created,
        existing=existing,
        total=total,
        status_counts=status_counts,
        isolated=isolated,
        failed=failed,
        missing_id=missing_id,
        first_error=first_error,
    )


def derive_monitor_status(
    *,
    success: bool,
    consecutive_failures: int,
    last_success_at: datetime | None,
    now: datetime,
) -> str:
    """根据本轮结果与最近成功时间推导监控状态（任务书 §五）。"""
    if not success:
        if consecutive_failures >= FAILED_AFTER_CONSECUTIVE:
            return MONITOR_FAILED
        return MONITOR_DEGRADED
    if last_success_at is None:
        return MONITOR_UNKNOWN
    if now - last_success_at > STALE_AFTER:
        return MONITOR_STALE
    return MONITOR_HEALTHY


def update_capture_health(
    session: Session,
    fm_save_id: int,
    *,
    save_scope_key: str | None,
    current_save_id: str | None,
    discovered_count: int,
    completed_count: int,
    saved_count: int,
    parse_failed_count: int = 0,
    source_gap_count: int = 0,
    incremental_existing_count: int = 0,
    incremental_isolated_count: int = 0,
    incremental_failed_count: int = 0,
    game_date: date | None = None,
    scan_health: str = SCAN_HEALTH_OK,
    error: str | None = None,
    success: bool = True,
    at: datetime | None = None,
) -> CaptureHealth:
    """更新（或创建）一个存档的采集健康记录。

    ``discovered_count`` / ``completed_count`` / ``saved_count`` 为本轮数值；
    累计值由数据库真实行数统计，避免重复扫描把「累计保存」错误归零。
    """
    stamp = at or utcnow()
    row = session.scalar(select(CaptureHealth).where(CaptureHealth.fm_save_id == fm_save_id))
    if row is None:
        row = CaptureHealth(fm_save_id=fm_save_id)
        session.add(row)
    row.save_scope_key = save_scope_key
    row.current_save_id = current_save_id
    row.last_scan_at = stamp
    if success:
        row.last_success_at = stamp
    if game_date is not None:
        row.game_date = game_date
    row.discovered_count = discovered_count
    row.completed_count = completed_count
    row.saved_count = saved_count
    row.parse_failed_count = parse_failed_count
    row.source_gap_count = source_gap_count
    row.incremental_discovered_count = discovered_count
    row.incremental_created_count = saved_count
    row.incremental_existing_count = incremental_existing_count
    row.incremental_isolated_count = incremental_isolated_count
    row.incremental_failed_count = incremental_failed_count
    # 累计值按数据库真实行数统计（重复扫描不会清零）。
    row.cumulative_saved_count = _count_observations(session, fm_save_id)
    row.cumulative_completed_count = _count_observations(
        session, fm_save_id, status=STATUS_COMPLETED
    )
    row.no_id_count = _count_isolated(session, fm_save_id)
    if success:
        row.consecutive_failures = 0
    else:
        row.consecutive_failures = (row.consecutive_failures or 0) + 1
    if error is not None:
        row.last_error = error
        row.last_error_at = stamp
    row.monitor_status = derive_monitor_status(
        success=success,
        consecutive_failures=row.consecutive_failures or 0,
        last_success_at=row.last_success_at,
        now=stamp,
    )
    row.scan_health = scan_health
    session.flush()
    return row


def mark_capture_stopped(
    session: Session, fm_save_id: int, *, at: datetime | None = None
) -> CaptureHealth | None:
    """标记采集服务已停止（游戏关闭 / 监控进程退出）。"""
    row = session.scalar(select(CaptureHealth).where(CaptureHealth.fm_save_id == fm_save_id))
    if row is None:
        return None
    row.monitor_status = MONITOR_STOPPED
    row.scan_health = "STOPPED"
    row.updated_at = at or utcnow()
    session.flush()
    return row


def _count_observations(session: Session, fm_save_id: int, *, status: str | None = None) -> int:
    stmt = select(func.count(RawTransferObservation.id)).where(
        RawTransferObservation.fm_save_id == fm_save_id
    )
    if status is not None:
        stmt = stmt.where(RawTransferObservation.transfer_status == status)
    return session.scalar(stmt) or 0


def _count_isolated(session: Session, fm_save_id: int) -> int:
    return (
        session.scalar(
            select(func.count(RawTransferObservation.id)).where(
                RawTransferObservation.fm_save_id == fm_save_id,
                RawTransferObservation.verification_status == "ISOLATED",
            )
        )
        or 0
    )


def health_payload(row: CaptureHealth) -> dict[str, Any]:
    return {
        "save_id": row.fm_save_id,
        "save_scope_key": row.save_scope_key,
        "current_save_id": row.current_save_id,
        "last_scan_at": row.last_scan_at.isoformat() if row.last_scan_at else None,
        "last_success_at": row.last_success_at.isoformat() if row.last_success_at else None,
        "game_date": row.game_date.isoformat() if row.game_date else None,
        "discovered_count": row.discovered_count,
        "completed_count": row.completed_count,
        "saved_count": row.saved_count,
        "parse_failed_count": row.parse_failed_count,
        "source_gap_count": row.source_gap_count,
        "incremental_discovered_count": row.incremental_discovered_count,
        "incremental_created_count": row.incremental_created_count,
        "incremental_existing_count": row.incremental_existing_count,
        "incremental_isolated_count": row.incremental_isolated_count,
        "incremental_failed_count": row.incremental_failed_count,
        "cumulative_saved_count": row.cumulative_saved_count,
        "cumulative_completed_count": row.cumulative_completed_count,
        "no_id_count": row.no_id_count,
        "consecutive_failures": row.consecutive_failures,
        "monitor_status": row.monitor_status,
        "scan_health": row.scan_health,
        "last_error": row.last_error,
        "last_error_at": row.last_error_at.isoformat() if row.last_error_at else None,
    }


def _str_or_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text or None
