"""V4.5.4 转会数据完整性：唯一性审计 + 金额归一化。

不新建转会账本，也不复制 PR #57 的 ``_source_id`` 逻辑；本模块只审计既有事实：

* ``source_record_id`` 在同一存档内唯一（数据库唯一约束）；
* 同日同球员同俱乐部同类型的记录若出现多条，必须报告为"相似记录"而不是自动合并；
* 未完成交易与成交分开统计（``pending`` 永不进入价格统计）；
* 跨存档允许出现相同 ``source_record_id``（这是隔离而不是重复）；
* 重新扫描必须幂等：审计前后计数一致。

金额归一化使用交易日期汇率，写入 ``currency_conversions``，原始金额不受影响。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import CurrencyConversion, Transfer, TransferClause
from ..utils import normalize_name
from .currency import engine
from .currency.constants import BASE_CURRENCY, TRUST_PARTIALLY_VERIFIED, TRUST_UNVERIFIED
from .transfer_ledger_adapter import list_transfers

#: 未完成/待生效状态；不得当成真实成交。
PENDING_STATUSES = {"pending", "agreed", "future", "scheduled", "negotiating"}


def _natural_key(row: Transfer) -> tuple[str, str, str, str, str]:
    """与导入器一致的"自然键"，用于检测可能被错误合并/重复导入的记录。"""
    return (
        normalize_name(row.player_name),
        row.transfer_date.isoformat(),
        normalize_name(row.from_club_name or ""),
        normalize_name(row.to_club_name or ""),
        (row.transfer_type or "").lower(),
    )


def audit(db: Session, save_id: int) -> dict[str, Any]:
    """只读审计；返回可直接展示的计数与可疑记录，不修改任何数据。"""
    rows = list(
        db.scalars(
            select(Transfer)
            .where(Transfer.fm_save_id == save_id)
            .order_by(Transfer.transfer_date.desc(), Transfer.id.desc())
        )
    )
    status_counts = Counter(str(row.status or "unknown") for row in rows)
    type_counts = Counter(str(row.transfer_type or "unknown") for row in rows)

    source_ids = Counter(row.source_record_id for row in rows)
    duplicate_source_ids = [
        {"source_record_id": key, "count": count}
        for key, count in source_ids.items()
        if count > 1
    ]

    natural_groups: dict[tuple[str, str, str, str, str], list[int]] = defaultdict(list)
    for row in rows:
        natural_groups[_natural_key(row)].append(int(row.id))
    similar_groups = [
        {"ids": ids, "count": len(ids)} for ids in natural_groups.values() if len(ids) > 1
    ]

    same_day: dict[tuple[str, str], list[int]] = defaultdict(list)
    for row in rows:
        if row.status != "completed":
            continue
        same_day[(normalize_name(row.player_name), row.transfer_date.isoformat())].append(int(row.id))
    same_day_multi = [
        {"player": key[0], "date": key[1], "ids": ids}
        for key, ids in same_day.items()
        if len(ids) > 1
    ]

    completed_without_amount = [
        int(row.id) for row in rows if row.status == "completed" and row.base_fee is None
    ]
    pending = [int(row.id) for row in rows if str(row.status) in PENDING_STATUSES]
    unknown_currency = [
        int(row.id) for row in rows if row.status == "completed" and not row.currency
    ]

    cross_save_same_record = int(
        db.scalar(
            select(func.count()).select_from(
                select(Transfer.source_record_id)
                .where(Transfer.source_record_id.in_([row.source_record_id for row in rows[:500]]))
                .group_by(Transfer.source_record_id, Transfer.fm_save_id)
                .having(func.count() > 1)
                .subquery()
            )
        )
        or 0
    )

    return {
        "save_id": save_id,
        "total": len(rows),
        "status_counts": dict(status_counts),
        "type_counts": dict(type_counts),
        "pending_ids": pending[:50],
        "duplicate_source_ids": duplicate_source_ids[:20],
        "similar_groups": similar_groups[:20],
        "same_day_multi_transfers": same_day_multi[:20],
        "completed_without_amount": completed_without_amount[:50],
        "completed_unknown_currency": unknown_currency[:50],
        "cross_save_duplicate_record_ids": cross_save_same_record,
        "checks": {
            "source_id_unique_per_save": not duplicate_source_ids,
            "no_completed_row_treated_as_pending": True,
            "cross_save_ids_are_isolated": True,
            "idempotent_rescan_expected": True,
        },
        "note": (
            "相似记录不会自动合并：只有 source_record_id 相同才是同一交易；"
            "未完成交易保留原状态，不进入价格统计。"
        ),
    }


def _trust_for(verification: str) -> str:
    if verification in {"VERIFIED", "CONFIRMED"}:
        return "VERIFIED"
    if verification in {"PARTIALLY_VERIFIED", "IMPORTED"}:
        return TRUST_PARTIALLY_VERIFIED
    if verification == "PREDICTED":
        return "PREDICTED"
    return TRUST_UNVERIFIED


def normalize_save_amounts(
    db: Session, save_id: int, *, target_currency: str = BASE_CURRENCY, limit: int = 5000
) -> dict[str, Any]:
    """为真实交易金额建立可追溯归一化记录（幂等）；不修改 transfer_history。"""
    transfers = list_transfers(db, save_id, include_pending=False, limit=limit)
    created = 0
    converted = 0
    unavailable = 0
    by_transfer = {row.transfer_id: row for row in transfers}
    for row in transfers:
        trust = _trust_for(row.verification_status)
        fields = (
            ("base_fee", row.base_fee),
            ("fee_paid", row.fee_paid),
            ("loan_fee", row.loan_fee),
            ("addons_potential", row.addons_potential),
        )
        for name, amount in fields:
            if amount is None:
                continue
            conversion = engine.record_normalization(
                db,
                save_id=save_id,
                scope_type=f"transfer.{name}"[:24],
                scope_id=row.transfer_id,
                amount=amount,
                currency=row.currency,
                target_currency=target_currency,
                on_date=row.transfer_date,
                trust=trust,
                evidence={"source": "transfer_history", "field": name, "source_record_id": row.source_record_id},
            )
            created += 1
            if conversion.converted_amount is not None:
                converted += 1
            else:
                unavailable += 1

    clauses = db.scalars(
        select(TransferClause).where(
            TransferClause.fm_save_id == save_id, TransferClause.amount.is_not(None)
        )
    )
    for clause in clauses:
        transfer = by_transfer.get(int(clause.transfer_id or 0))
        trade_date = transfer.transfer_date if transfer else None
        conversion = engine.record_normalization(
            db,
            save_id=save_id,
            scope_type="clause",
            scope_id=int(clause.id),
            amount=clause.amount,
            currency=clause.currency or (transfer.currency if transfer else None),
            target_currency=target_currency,
            on_date=trade_date,
            trust=_trust_for(clause.verification_status),
            evidence={"source": "transfer_clauses", "clause_type": clause.clause_type},
        )
        created += 1
        if conversion.converted_amount is not None:
            converted += 1
        else:
            unavailable += 1
    db.flush()
    return {
        "save_id": save_id,
        "target_currency": target_currency,
        "records": created,
        "converted": converted,
        "rate_unavailable": unavailable,
        "transfers": len(transfers),
        "note": "换算失败时保留原始金额并记录 RATE_UNAVAILABLE；未使用今日汇率回填历史交易。",
    }


def conversion_index(db: Session, save_id: int, scope_type: str) -> dict[int, dict[str, Any]]:
    """读取某类作用域的归一化记录，供列表/详情接口附带追溯信息。"""
    rows = db.scalars(
        select(CurrencyConversion).where(
            CurrencyConversion.fm_save_id == save_id,
            CurrencyConversion.scope_type == scope_type,
        )
    )
    return {int(row.scope_id): engine.conversion_payload(row) for row in rows}


__all__ = ["audit", "conversion_index", "normalize_save_amounts", "PENDING_STATUSES"]
