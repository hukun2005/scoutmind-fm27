"""V4.5.5 数据情报审计：把真实存档、转会、条款、AI 学习与货币接到同一份报告。

本模块**只读**，不写任何表。所有数字都来自当前数据库真实统计；没有数据的项
明确返回 ``UNKNOWN`` / ``NOT_AVAILABLE``，不使用预设基线或模拟值。

设计目标（对应任务书 §十）：

* 每项结论都带来源与限制，便于验收与排障；
* 未完成交易、未识别币种、不可读条款分别统计，互不混用；
* AI 学习的真实/部分验证/未验证/预测样本严格分开。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    ClubTransferProfile,
    ClubTransferRelationship,
    CurrencyConversion,
    DataSourceHealth,
    FmSave,
    PassiveSyncState,
    Transfer,
    TransferClause,
    TransferLearningEvent,
    TransferLedgerRun,
)
from ..utils import iso
from . import clause_coverage
from .club_relationships import MIN_RELATIONSHIP_SAMPLE
from .currency import detection, engine
from .currency.constants import (
    CONVERSION_CONVERTED,
    CONVERSION_RATE_UNAVAILABLE,
    CONVERSION_UNKNOWN_CURRENCY,
    SUPPORTED_CURRENCIES,
    normalize_currency,
)
from .transfer_integrity import PENDING_STATUSES
from .transfer_ledger_adapter import capabilities

#: 学习事件的可信度分层；与货币/条款共用同一套口径。
TRUST_BUCKETS = ("VERIFIED", "PARTIALLY_VERIFIED", "UNVERIFIED", "PREDICTED")


def _count(db: Session, stmt: Any) -> int:
    return int(db.scalar(stmt) or 0)


def _group_counts(db: Session, stmt: Any) -> dict[str, int]:
    return {
        str(key or "UNKNOWN"): int(value)
        for key, value in db.execute(stmt).all()
    }


def _save_block(db: Session, save: FmSave) -> dict[str, Any]:
    return {
        "save_id": save.id,
        "name": save.name,
        "game_version": save.game_version,
        "game_build": save.game_build,
        "created_at": iso(save.created_at),
        "updated_at": iso(save.updated_at),
    }


def _transfer_block(db: Session, save_id: int) -> dict[str, Any]:
    base = select(func.count(Transfer.id)).where(Transfer.fm_save_id == save_id)
    status = _group_counts(
        db,
        select(Transfer.status, func.count(Transfer.id))
        .where(Transfer.fm_save_id == save_id)
        .group_by(Transfer.status),
    )
    verification = _group_counts(
        db,
        select(Transfer.verification_status, func.count(Transfer.id))
        .where(Transfer.fm_save_id == save_id)
        .group_by(Transfer.verification_status),
    )
    by_type = _group_counts(
        db,
        select(Transfer.transfer_type, func.count(Transfer.id))
        .where(Transfer.fm_save_id == save_id)
        .group_by(Transfer.transfer_type),
    )
    pending = sum(count for key, count in status.items() if key.lower() in PENDING_STATUSES)
    with_amount = _count(
        db, base.where(Transfer.base_fee.is_not(None))
    )
    unknown_currency = _count(
        db,
        select(func.count(Transfer.id)).where(
            Transfer.fm_save_id == save_id,
            (Transfer.currency.is_(None)) | (Transfer.currency == "UNKNOWN"),
        ),
    )
    learning_eligible = _count(
        db, base.where(Transfer.learning_eligible.is_(True))
    )
    return {
        "total": _count(db, base),
        "by_status": status,
        "by_type": by_type,
        "by_verification": verification,
        "pending": pending,
        "completed": int(status.get("completed", 0)),
        "with_amount": with_amount,
        "unknown_currency": unknown_currency,
        "learning_eligible": learning_eligible,
        "currency_values": _group_counts(
            db,
            select(Transfer.currency, func.count(Transfer.id))
            .where(Transfer.fm_save_id == save_id)
            .group_by(Transfer.currency),
        ),
    }


def _learning_block(db: Session, save_id: int) -> dict[str, Any]:
    where = TransferLearningEvent.fm_save_id == save_id
    by_type = _group_counts(
        db,
        select(TransferLearningEvent.event_type, func.count(TransferLearningEvent.id))
        .where(where)
        .group_by(TransferLearningEvent.event_type),
    )
    by_verification = _group_counts(
        db,
        select(TransferLearningEvent.verification_status, func.count(TransferLearningEvent.id))
        .where(where)
        .group_by(TransferLearningEvent.verification_status),
    )
    eligible = _count(
        db,
        select(func.count(TransferLearningEvent.id)).where(
            where, TransferLearningEvent.learning_eligible.is_(True)
        ),
    )
    with_amount = _count(
        db,
        select(func.count(TransferLearningEvent.id)).where(
            where, TransferLearningEvent.amount.is_not(None)
        ),
    )
    unknown_currency = _count(
        db,
        select(func.count(TransferLearningEvent.id)).where(
            where,
            TransferLearningEvent.amount.is_not(None),
            (TransferLearningEvent.currency.is_(None))
            | (TransferLearningEvent.currency == "UNKNOWN"),
        ),
    )
    relationships = _count(
        db,
        select(func.count(ClubTransferRelationship.id)).where(
            ClubTransferRelationship.fm_save_id == save_id
        ),
    )
    sufficient = _count(
        db,
        select(func.count(ClubTransferRelationship.id)).where(
            ClubTransferRelationship.fm_save_id == save_id,
            ClubTransferRelationship.sample_size >= MIN_RELATIONSHIP_SAMPLE,
        ),
    )
    profiles = _count(
        db,
        select(func.count(ClubTransferProfile.id)).where(ClubTransferProfile.fm_save_id == save_id),
    )
    bidirectional = _count(
        db,
        select(func.count(ClubTransferProfile.id)).where(
            ClubTransferProfile.fm_save_id == save_id,
            ClubTransferProfile.stats_json.like("%ledger_bidirectional%"),
        ),
    )
    normalized_events = _count(
        db,
        select(func.count(CurrencyConversion.id)).where(
            CurrencyConversion.fm_save_id == save_id,
            CurrencyConversion.scope_type == "learning_event",
            CurrencyConversion.converted_amount.is_not(None),
        ),
    )
    latest = db.scalar(
        select(TransferLearningEvent.observed_at)
        .where(where)
        .order_by(TransferLearningEvent.observed_at.desc())
        .limit(1)
    )
    trust = {bucket: int(by_verification.get(bucket, 0)) for bucket in TRUST_BUCKETS}
    return {
        "events_total": sum(by_type.values()),
        "events_by_type": by_type,
        "events_by_verification": by_verification,
        "trust_buckets": trust,
        "trust_separated": True,
        "eligible_events": eligible,
        "events_with_amount": with_amount,
        "events_without_currency": unknown_currency,
        "normalized_events": normalized_events,
        "club_profiles": profiles,
        "clubs_with_bidirectional_profile": bidirectional,
        "relationships": relationships,
        "relationships_with_sufficient_sample": sufficient,
        "min_relationship_sample": MIN_RELATIONSHIP_SAMPLE,
        "latest_event_at": iso(latest),
        "note": "PREDICTED 样本单独计数，永不并入 VERIFIED；样本不足不生成确定性结论。",
    }


def _currency_block(db: Session, save_id: int) -> dict[str, Any]:
    profile = detection.resolved_currency(db, save_id)
    statuses = _group_counts(
        db,
        select(CurrencyConversion.status, func.count(CurrencyConversion.id))
        .where(CurrencyConversion.fm_save_id == save_id)
        .group_by(CurrencyConversion.status),
    )
    clause_currencies = _group_counts(
        db,
        select(TransferClause.currency, func.count(TransferClause.id))
        .where(TransferClause.fm_save_id == save_id, TransferClause.currency.is_not(None))
        .group_by(TransferClause.currency),
    )
    total = sum(statuses.values())
    converted = int(statuses.get(CONVERSION_CONVERTED, 0))
    rate_unavailable = int(statuses.get(CONVERSION_RATE_UNAVAILABLE, 0))
    unknown_currency = int(statuses.get(CONVERSION_UNKNOWN_CURRENCY, 0))
    return {
        "save_currency": profile,
        "cross_currency_allowed": bool(profile.get("currency")),
        "conversion_records": total,
        "conversion_status_counts": statuses,
        "converted": converted,
        "rate_unavailable": rate_unavailable,
        "unknown_currency_records": unknown_currency,
        "conversion_ratio": round(converted / total, 4) if total else None,
        "clause_currencies": clause_currencies,
        "rates": engine.rates_summary(db),
        "supported": list(SUPPORTED_CURRENCIES),
        "rules": {
            "original_amount_immutable": True,
            "historical_rate_required": True,
            "unknown_never_assumed": True,
            "decimal_math": True,
        },
    }


def _background_block(db: Session, save_id: int) -> dict[str, Any]:
    state = db.scalar(
        select(PassiveSyncState)
        .where(PassiveSyncState.fm_save_id == save_id)
        .order_by(PassiveSyncState.updated_at.desc())
        .limit(1)
    )
    sources = [
        {
            "source_type": row.source_type,
            "status": row.status,
            "capability_status": row.capability_status,
            "latency_ms": row.latency_ms,
            "consecutive_failures": row.consecutive_failures,
            "last_ok_at": iso(row.last_ok_at),
            "last_error": row.last_error,
        }
        for row in db.scalars(
            select(DataSourceHealth).where(DataSourceHealth.fm_save_id == save_id)
        )
    ]
    latest_run = db.scalar(
        select(TransferLedgerRun)
        .where(TransferLedgerRun.fm_save_id == save_id)
        .order_by(TransferLedgerRun.id.desc())
        .limit(1)
    )
    checkpoint: dict[str, Any] = {}
    if state is not None:
        try:
            checkpoint = json.loads(state.checkpoint_json or "{}")
        except ValueError:
            checkpoint = {}
    return {
        "phase": None if state is None else state.phase,
        "enabled": None if state is None else state.enabled,
        "identity_status": None if state is None else state.identity_status,
        "save_scope_key": None if state is None else state.save_scope_key,
        "game_date": iso(state.game_date) if state is not None else None,
        "last_tick_at": iso(state.last_tick_at) if state is not None else None,
        "last_success_at": iso(state.last_success_at) if state is not None else None,
        "consecutive_failures": None if state is None else state.consecutive_failures,
        "last_error": None if state is None else state.last_error,
        "sources": sources,
        "latest_ledger_run": (
            None
            if latest_run is None
            else {
                "run_key": latest_run.run_key,
                "game_build": latest_run.game_build,
                "game_date": iso(latest_run.game_date),
                "rows_total": latest_run.rows_total,
                "rows_completed": latest_run.rows_completed,
                "rows_pending": latest_run.rows_pending,
                "transactions_verified": latest_run.transactions_verified,
                "clauses_total": latest_run.clauses_total,
                "installments_total": latest_run.installments_total,
                "status": latest_run.status,
                "finished_at": iso(latest_run.finished_at),
            }
        ),
        "checkpoint_keys": sorted(checkpoint.keys()),
    }


def limitations(
    transfers: dict[str, Any],
    clauses: dict[str, Any],
    payments: dict[str, Any],
    learning: dict[str, Any],
    currency: dict[str, Any],
    caps: dict[str, Any],
) -> list[dict[str, Any]]:
    """按真实统计生成限制清单；没有证据时不臆造问题。"""
    items: list[dict[str, Any]] = []
    if currency["save_currency"].get("currency") is None:
        items.append(
            {
                "key": "save_currency_unknown",
                "severity": "HIGH",
                "detail": (
                    "FM27 存档不声明币种，自动识别为 UNKNOWN；未确认前所有跨币种金额比较被禁用。"
                    "可在货币设置中显式声明存档货币（人工证据）。"
                ),
            }
        )
    elif currency["conversion_records"] == 0 and transfers["with_amount"]:
        items.append(
            {
                "key": "amounts_not_normalized",
                "severity": "MEDIUM",
                "detail": "存在金额记录但尚未做金额归一化；可调用 /transfer-integrity/normalize。",
            }
        )
    if currency["rate_unavailable"]:
        items.append(
            {
                "key": "historical_rate_missing",
                "severity": "MEDIUM",
                "detail": (
                    f"{currency['rate_unavailable']} 条金额缺少交易日及之前的历史汇率，"
                    "已保留原始金额并标记 RATE_UNAVAILABLE；未使用今日汇率回填。"
                ),
            }
        )
    clause_stats = clauses.get("status_counts", {})
    if clause_stats.get("TERMS_INACCESSIBLE"):
        items.append(
            {
                "key": "clause_fields_inaccessible",
                "severity": "MEDIUM",
                "detail": (
                    f"{clause_stats['TERMS_INACCESSIBLE']} 类条款在当前数据模型/存档中没有对应字段；"
                    "保持不可读，不推断为“没有条款”。"
                ),
            }
        )
    if transfers["pending"]:
        items.append(
            {
                "key": "pending_not_completed",
                "severity": "INFO",
                "detail": f"{transfers['pending']} 笔待生效交易不计入成交价格统计。",
            }
        )
    if payments.get("status") != "AVAILABLE":
        items.append(
            {
                "key": "payment_outcomes_missing",
                "severity": "MEDIUM",
                "detail": (
                    "存档未提供条款触发与实际支付结果；预测值不会冒充实际支付。"
                ),
            }
        )
    if learning["events_total"] == 0 and not learning.get("clubs_with_bidirectional_profile"):
        items.append(
            {
                "key": "no_learning_events",
                "severity": "INFO",
                "detail": "当前存档还没有进入 AI 学习库的已验证事件。",
            }
        )
    elif learning["events_total"] == 0 and learning.get("clubs_with_bidirectional_profile"):
        items.append(
            {
                "key": "event_pipeline_needs_player_instance",
                "severity": "INFO",
                "detail": (
                    f"已有 {learning['clubs_with_bidirectional_profile']} 个俱乐部双向画像来自真实账本；"
                    "逐笔学习事件管线需要 PlayerInstance 关联，当前存档未导入球员实例，"
                    "因此 event 级统计为空（不是没有交易）。"
                ),
            }
        )
    if not caps.get("clause_outcomes"):
        items.append(
            {
                "key": "clause_outcome_table_absent",
                "severity": "INFO",
                "detail": "条款结果表不存在：支付结果只能报告 NOT_AVAILABLE。",
            }
        )
    return items


def audit_save(db: Session, save_id: int) -> dict[str, Any]:
    """生成一份可重复计算的数据情报审计（只读）。"""
    save = db.get(FmSave, save_id)
    if save is None:
        raise ValueError("save not found")
    caps = capabilities(db)
    transfers = _transfer_block(db, save_id)
    clauses = clause_coverage.clause_coverage(db, save_id)
    payments = clause_coverage.payment_outcomes(db, save_id)
    learning = _learning_block(db, save_id)
    currency = _currency_block(db, save_id)
    background = _background_block(db, save_id)
    return {
        "version": "v4.5.5",
        "generated_at": iso(datetime.now(timezone.utc)),
        "save": _save_block(db, save),
        "transfers": transfers,
        "clauses": clauses,
        "payments": payments,
        "learning": learning,
        "currency": currency,
        "background": background,
        "capabilities": caps,
        "limitations": limitations(transfers, clauses, payments, learning, currency, caps),
        "rules": {
            "real_data_only": True,
            "predicted_separated": True,
            "pending_not_completed": True,
            "unknown_currency_not_compared": True,
            "no_clause_record_is_not_none": True,
        },
    }


__all__ = ["audit_save", "limitations"]
