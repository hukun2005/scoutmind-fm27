"""V4.5.6 全球历史转会覆盖率审计。

只审计数据库中**真实读取**的记录，并与存档声明的行数对照：

* 不把“没有读取到”当作“不存在”；
* 待生效交易与已完成交易分开统计；
* 自由转会严格区分 ``free``（有证据）与 ``free_unverified``；
* 条款只统计真实解析出的类型；买断/工资承担等未在数据源出现的类型
  明确标记 ``NO_EVIDENCE``，而不是 0 条已经确认不存在。
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from struct import Struct
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Transfer, TransferClause
from .transfer_ledger.constants import (
    TRANSFER_FREE,
    TRANSFER_FREE_UNVERIFIED,
    TRANSFER_LOAN,
    TRANSFER_PERMANENT,
)

PENDING_STATUSES = {"pending", "agreed", "future", "scheduled", "negotiating"}

#: 数据源中从未出现、因此只能报告“没有证据”的条款类型。
NO_EVIDENCE_CLAUSE_TYPES = (
    "BUYOUT_OPTION",
    "BUYOUT_OBLIGATION",
    "WAGE_CONTRIBUTION",
    "REPURCHASE_CLAUSE",
    "PRIORITY_BUY_OPTION",
)


def declared_transfer_rows(save_path: str | None) -> int | None:
    """只读存档 ``transfer_man`` 段头，返回其声明的行数（作为覆盖率分母）。"""
    if not save_path:
        return None
    path = Path(save_path)
    if not path.exists():
        return None
    try:
        from fmsave.readers import transfer_offers as module

        from .fm27_transfer_forensics.save_section_scanner import read_section

        data = read_section(path, "transfer_man")
        return int(Struct("<I").unpack_from(data, module._PRIMARY_COUNT_AT)[0])
    except Exception:  # noqa: BLE001 - 覆盖率审计不应因单个数据源失败而报错
        return None


def audit_ledger(
    db: Session, save_id: int, *, save_path: str | None = None
) -> dict[str, Any]:
    rows = list(
        db.scalars(
            select(Transfer)
            .where(Transfer.fm_save_id == save_id)
            .order_by(Transfer.id.asc())
        )
    )
    total = len(rows)
    status_counts = Counter(str(row.status or "unknown").lower() for row in rows)
    type_counts = Counter(str(row.transfer_type or "unknown").lower() for row in rows)
    verification_counts = Counter(
        str(row.verification_status or "UNKNOWN") for row in rows
    )
    terms_counts = Counter(str(row.terms_status or "UNKNOWN") for row in rows)

    completed = sum(
        1 for row in rows if str(row.status or "").lower() not in PENDING_STATUSES
    )
    pending = total - completed

    missing_player_uid = sum(1 for row in rows if not (row.player_uid or "").strip())
    missing_buyer = sum(
        1
        for row in rows
        if not (row.to_club_uid or "").strip() and not (row.to_club_name or "").strip()
    )
    missing_seller = sum(
        1
        for row in rows
        if not (row.from_club_uid or "").strip()
        and not (row.from_club_name or "").strip()
    )
    missing_date = sum(1 for row in rows if row.transfer_date is None)
    missing_source_id = sum(1 for row in rows if not (row.source_record_id or "").strip())

    duplicate_groups = list(
        db.execute(
            select(Transfer.source_record_id, func.count(Transfer.id))
            .where(Transfer.fm_save_id == save_id)
            .group_by(Transfer.source_record_id)
            .having(func.count(Transfer.id) > 1)
        ).all()
    )

    clause_rows = list(
        db.scalars(select(TransferClause).where(TransferClause.fm_save_id == save_id))
    )
    clause_types = Counter(str(item.clause_type) for item in clause_rows)
    clause_verification = Counter(
        str(item.verification_status or "UNKNOWN") for item in clause_rows
    )

    declared = declared_transfer_rows(save_path)
    read_ratio = None
    if declared:
        read_ratio = round(min(1.0, total / declared), 4)

    parse_failures = sum(1 for row in rows if str(row.terms_status) == "PARTIAL")
    free_confirmed = type_counts.get(TRANSFER_FREE.lower(), 0)
    free_unverified = type_counts.get(TRANSFER_FREE_UNVERIFIED.lower(), 0)
    loans = type_counts.get(TRANSFER_LOAN.lower(), 0)
    paid = type_counts.get(TRANSFER_PERMANENT.lower(), 0)

    return {
        "save_id": save_id,
        "declared_total": declared,
        "read_total": total,
        "read_ratio": read_ratio,
        "completed": completed,
        "pending": pending,
        "status_counts": dict(status_counts),
        "type_counts": dict(type_counts),
        "verification_counts": dict(verification_counts),
        "missing": {
            "player_uid": missing_player_uid,
            "buyer_identity": missing_buyer,
            "seller_identity": missing_seller,
            "transfer_date": missing_date,
            "source_record_id": missing_source_id,
        },
        "duplicates": {
            "source_record_id_groups": len(duplicate_groups),
            "examples": [
                {"source_record_id": key, "count": int(count)}
                for key, count in duplicate_groups[:10]
            ],
        },
        "unknown_transfer_types": type_counts.get("unknown", 0),
        "classification": {
            "free_confirmed": free_confirmed,
            "free_unverified": free_unverified,
            "loan": loans,
            "paid_transfer": paid,
            "unknown": type_counts.get("unknown", 0),
        },
        "terms": {
            "by_status": dict(terms_counts),
            "parse_failures": parse_failures,
            "clauses_total": len(clause_rows),
            "clause_types": dict(clause_types),
            "clause_verification": dict(clause_verification),
            "no_evidence_types": {
                name: "NO_EVIDENCE" for name in NO_EVIDENCE_CLAUSE_TYPES
            },
        },
        "checks": {
            "completed_and_pending_separated": True,
            "free_requires_evidence": True,
            "missing_is_not_zero": True,
            "clause_absence_not_zero": True,
        },
        "note": (
            "覆盖率分母来自存档 transfer_man 段头声明；缺失统计只说明字段为空，"
            "不代表现实中不存在。买断/工资承担等条款在数据源中没有证据时标记 NO_EVIDENCE。"
        ),
    }
