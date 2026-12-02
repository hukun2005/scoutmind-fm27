"""V4.5.4 转会数据完整性 / 条款覆盖 / 支付结果 API。

所有端点只读取真实数据；没有证据时明确返回 UNKNOWN / NOT_AVAILABLE，
绝不补造金额或条款。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import FmSave
from ..services import clause_coverage, transfer_integrity, transfer_ledger_adapter
from .deps import get_active_save

router = APIRouter()


@router.get("/transfer-integrity/audit", summary="转会唯一性与完整性审计")
def audit(
    db: Session = Depends(get_db), save: FmSave = Depends(get_active_save)
) -> dict[str, Any]:
    return transfer_integrity.audit(db, save.id)


@router.get("/transfer-integrity/ledger", summary="当前存档可读取的交易账本视图")
def ledger(
    include_pending: bool = Query(default=True),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    rows = transfer_ledger_adapter.list_transfers(
        db, save.id, include_pending=include_pending, limit=limit + offset
    )
    page = rows[offset: offset + limit]
    return {
        "items": [row.to_dict() for row in page],
        "total": len(rows),
        "status_summary": transfer_ledger_adapter.status_summary(db, save.id),
        "capabilities": transfer_ledger_adapter.capabilities(db),
        "note": "未完成交易保留原状态，不会进入成交价格统计。",
    }


@router.get("/transfer-integrity/clauses", summary="条款读取覆盖报告")
def clauses(
    db: Session = Depends(get_db), save: FmSave = Depends(get_active_save)
) -> dict[str, Any]:
    return clause_coverage.clause_coverage(db, save.id)


@router.get("/transfer-integrity/payments", summary="条款触发与实际支付结果")
def payments(
    db: Session = Depends(get_db), save: FmSave = Depends(get_active_save)
) -> dict[str, Any]:
    return clause_coverage.payment_outcomes(db, save.id)


@router.post("/transfer-integrity/normalize", summary="按交易日汇率归一化真实金额（幂等）")
def normalize(
    target_currency: str = Query(default="EUR", min_length=3, max_length=4),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    result = transfer_integrity.normalize_save_amounts(
        db, save.id, target_currency=target_currency.upper()
    )
    db.commit()
    return result
