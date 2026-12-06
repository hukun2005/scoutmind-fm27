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

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Iterable

from sqlalchemy import select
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

    def to_dict(self) -> dict[str, Any]:
        return {
            "raw_observation_created": self.created,
            "raw_observation_existing": self.existing,
            "raw_observation_total": self.total,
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
    created = existing = total = 0
    status_counts: dict[str, int] = {}
    pending: list[RawTransferObservation] = []
    for record in records:
        total += 1
        evidence = _record_evidence(record)
        payload_json = json.dumps(evidence, sort_keys=True, ensure_ascii=False, default=str)
        payload_hash = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
        source_record_id = str(getattr(record, "source_record_id", "") or "")
        if not source_record_id:
            continue
        raw_status = str(getattr(record, "transaction_status", "") or "")
        status = map_status(raw_status)
        status_counts[status] = status_counts.get(status, 0) + 1
        observation_key = _sha(SOURCE_TYPE, source_record_id, status, payload_hash, length=48)
        if observation_key in existing_keys:
            existing += 1
            continue
        existing_keys.add(observation_key)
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
                verification_status=str(getattr(record, "verification", "UNVERIFIED") or "UNVERIFIED"),
            )
        )
        created += 1
        if len(pending) >= 1000:
            session.add_all(pending)
            session.flush()
            pending.clear()
    if pending:
        session.add_all(pending)
        session.flush()
    return ObservationCounts(
        created=created, existing=existing, total=total, status_counts=status_counts
    )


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
    scan_health: str = SCAN_HEALTH_OK,
    error: str | None = None,
    success: bool = True,
    at: datetime | None = None,
) -> CaptureHealth:
    """更新（或创建）一个存档的采集健康记录。"""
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
    row.discovered_count = discovered_count
    row.completed_count = completed_count
    row.saved_count = saved_count
    row.parse_failed_count = parse_failed_count
    row.source_gap_count = source_gap_count
    row.scan_health = scan_health
    row.last_error = error
    session.flush()
    return row


def health_payload(row: CaptureHealth) -> dict[str, Any]:
    return {
        "save_id": row.fm_save_id,
        "save_scope_key": row.save_scope_key,
        "current_save_id": row.current_save_id,
        "last_scan_at": row.last_scan_at.isoformat() if row.last_scan_at else None,
        "last_success_at": row.last_success_at.isoformat() if row.last_success_at else None,
        "discovered_count": row.discovered_count,
        "completed_count": row.completed_count,
        "saved_count": row.saved_count,
        "parse_failed_count": row.parse_failed_count,
        "source_gap_count": row.source_gap_count,
        "scan_health": row.scan_health,
        "last_error": row.last_error,
    }


def _str_or_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text or None
