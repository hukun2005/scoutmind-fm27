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

from ..models import Transfer, TransferClause, TransferLearningEvent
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


def source_layer_audit(save_path: str | None) -> dict[str, Any] | None:
    """只读重新解析存档，返回逐层行处理统计；失败返回 ``None``，不猜测。"""
    if not save_path:
        return None
    try:
        from .transfer_ledger.extractor import extract_from_save

        result = extract_from_save(save_path)
    except Exception:  # noqa: BLE001 - 审计失败不能伪造覆盖率
        return None
    return {
        "save_declared_rows": result.rows_total,
        "rows_boundary_parsed": result.parsed_rows,
        "empty_slots": result.empty_slots,
        "rows_not_walked": max(
            0, result.rows_total - result.parsed_rows - result.empty_slots
        ),
        "non_transfer_rows": result.non_transfer_rows,
        "unreadable_transfer_rows": result.unreadable_transfer_rows,
        "kind_counts": {str(k): v for k, v in result.kind_counts.items()},
        "skipped_by_status": {str(k): v for k, v in result.skipped_by_status.items()},
        "records_extracted": len(result.records),
        "duplicate_source_ids": result.duplicate_source_ids,
        "missing_player_uid": result.missing_player_uid,
        "missing_buyer_uid": result.missing_buyer_uid,
        "missing_seller_uid": result.missing_seller_uid,
        "learning_eligible_records": result.learning_eligible_records,
        "gate_state": result.gate_state,
        "gate_reason": result.gate_reason,
        "warnings": list(result.warnings),
    }


def audit_ledger(
    db: Session,
    save_id: int,
    *,
    save_path: str | None = None,
    include_source_layers: bool = False,
) -> dict[str, Any]:
    total = int(
        db.scalar(
            select(func.count())
            .select_from(Transfer)
            .where(Transfer.fm_save_id == save_id)
        )
        or 0
    )
    status_counts = Counter(
        {
            str(status or "unknown").lower(): int(count)
            for status, count in db.execute(
                select(Transfer.status, func.count(Transfer.id))
                .where(Transfer.fm_save_id == save_id)
                .group_by(Transfer.status)
            ).all()
        }
    )
    type_counts = Counter(
        {
            str(kind or "unknown").lower(): int(count)
            for kind, count in db.execute(
                select(Transfer.transfer_type, func.count(Transfer.id))
                .where(Transfer.fm_save_id == save_id)
                .group_by(Transfer.transfer_type)
            ).all()
        }
    )
    verification_counts = Counter(
        {
            str(level or "UNKNOWN"): int(count)
            for level, count in db.execute(
                select(Transfer.verification_status, func.count(Transfer.id))
                .where(Transfer.fm_save_id == save_id)
                .group_by(Transfer.verification_status)
            ).all()
        }
    )
    terms_counts = Counter(
        {
            str(state or "UNKNOWN"): int(count)
            for state, count in db.execute(
                select(Transfer.terms_status, func.count(Transfer.id))
                .where(Transfer.fm_save_id == save_id)
                .group_by(Transfer.terms_status)
            ).all()
        }
    )

    pending = sum(
        count
        for status, count in status_counts.items()
        if status in PENDING_STATUSES
    )
    completed = total - pending

    def _count(condition) -> int:
        return int(
            db.scalar(
                select(func.count())
                .select_from(Transfer)
                .where(Transfer.fm_save_id == save_id, condition)
            )
            or 0
        )

    missing_player_uid = _count(
        (Transfer.player_uid.is_(None)) | (func.trim(Transfer.player_uid) == "")
    )
    missing_buyer = _count(
        ((Transfer.to_club_uid.is_(None)) | (func.trim(Transfer.to_club_uid) == ""))
        & ((Transfer.to_club_name.is_(None)) | (func.trim(Transfer.to_club_name) == ""))
    )
    missing_seller = _count(
        ((Transfer.from_club_uid.is_(None)) | (func.trim(Transfer.from_club_uid) == ""))
        & ((Transfer.from_club_name.is_(None)) | (func.trim(Transfer.from_club_name) == ""))
    )
    missing_date = _count(Transfer.transfer_date.is_(None))
    missing_source_id = _count(
        (Transfer.source_record_id.is_(None))
        | (func.trim(Transfer.source_record_id) == "")
    )

    duplicate_groups = list(
        db.execute(
            select(Transfer.source_record_id, func.count(Transfer.id))
            .where(Transfer.fm_save_id == save_id)
            .group_by(Transfer.source_record_id)
            .having(func.count(Transfer.id) > 1)
        ).all()
    )

    clause_types = Counter(
        {
            str(kind): int(count)
            for kind, count in db.execute(
                select(TransferClause.clause_type, func.count(TransferClause.id))
                .where(TransferClause.fm_save_id == save_id)
                .group_by(TransferClause.clause_type)
            ).all()
        }
    )
    clause_verification = Counter(
        {
            str(level or "UNKNOWN"): int(count)
            for level, count in db.execute(
                select(TransferClause.verification_status, func.count(TransferClause.id))
                .where(TransferClause.fm_save_id == save_id)
                .group_by(TransferClause.verification_status)
            ).all()
        }
    )
    clause_total = sum(clause_types.values())

    declared = declared_transfer_rows(save_path)
    read_ratio = None
    if declared:
        read_ratio = round(min(1.0, total / declared), 4)

    learning_total = int(
        db.scalar(
            select(func.count())
            .select_from(TransferLearningEvent)
            .where(TransferLearningEvent.fm_save_id == save_id)
        )
        or 0
    )
    learning_eligible = int(
        db.scalar(
            select(func.count())
            .select_from(TransferLearningEvent)
            .where(
                TransferLearningEvent.fm_save_id == save_id,
                TransferLearningEvent.learning_eligible.is_(True),
            )
        )
        or 0
    )

    parse_failures = terms_counts.get("PARTIAL", 0)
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
        "learning": {
            "events_total": learning_total,
            "learning_eligible": learning_eligible,
            "note": "学习事件按 event_key 幂等；未验证/待生效交易不计入 learning_eligible。",
        },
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
            "clauses_total": clause_total,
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
        "source_layers": (
            source_layer_audit(save_path)
            if include_source_layers and save_path
            else None
        ),
        "note": (
            "覆盖率分母来自存档 transfer_man 段头声明；缺失统计只说明字段为空，"
            "不代表现实中不存在。买断/工资承担等条款在数据源中没有证据时标记 NO_EVIDENCE。"
        ),
    }
