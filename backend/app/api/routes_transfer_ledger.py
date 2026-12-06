"""V4.5.3-R1 历史转会账本与条款 API。

只读查询 + 一次显式的只读同步。所有计数来自数据库真实统计；
候选/未验证记录不得显示为已验证交易。
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (
    FmSave,
    Transfer,
    TransferClause,
    TransferClauseOutcome,
    TransferLedgerRun,
    TransferPaymentInstallment,
)
from ..services.save_path_guard import SavePathSecurityError, resolve_active_save_path
from ..services.transfer_ledger.sync import PassiveTransferSyncSupervisor
from .deps import get_active_save

router = APIRouter()


def _save_or_404(db: Session, save_id: int) -> FmSave:
    save = db.get(FmSave, save_id)
    if save is None:
        raise HTTPException(status_code=404, detail="存档不存在")
    return save


def _latest_run(db: Session, save_id: int) -> TransferLedgerRun | None:
    return db.scalar(
        select(TransferLedgerRun)
        .where(TransferLedgerRun.fm_save_id == save_id)
        .order_by(TransferLedgerRun.id.desc())
    )


@router.get("/transfer-ledger/status")
def ledger_status(save_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    _save_or_404(db, save_id)
    run = _latest_run(db, save_id)
    transactions = db.scalar(
        select(func.count(Transfer.id)).where(Transfer.fm_save_id == save_id)
    ) or 0
    verified = db.scalar(
        select(func.count(Transfer.id)).where(
            Transfer.fm_save_id == save_id, Transfer.verification_status == "VERIFIED"
        )
    ) or 0
    learning = db.scalar(
        select(func.count(Transfer.id)).where(
            Transfer.fm_save_id == save_id, Transfer.learning_eligible.is_(True)
        )
    ) or 0
    clauses = db.scalar(
        select(func.count(TransferClause.id)).where(TransferClause.fm_save_id == save_id)
    ) or 0
    installments = db.scalar(
        select(func.count(TransferPaymentInstallment.id)).where(
            TransferPaymentInstallment.fm_save_id == save_id
        )
    ) or 0
    outcomes = db.scalar(
        select(func.count(TransferClauseOutcome.id)).where(
            TransferClauseOutcome.fm_save_id == save_id
        )
    ) or 0
    return {
        "save_id": save_id,
        "transactions": int(transactions),
        "verified": int(verified),
        "learning_eligible": int(learning),
        "clauses": int(clauses),
        "installments": int(installments),
        "clause_outcomes": int(outcomes),
        "last_run": (
            {
                "run_key": run.run_key,
                "status": run.status,
                "game_build": run.game_build,
                "game_date": run.game_date.isoformat() if run.game_date else None,
                "section_schema": run.section_schema,
                "rows_total": run.rows_total,
                "transactions_verified": run.transactions_verified,
                "transactions_partial": run.transactions_partial,
                "transactions_unverified": run.transactions_unverified,
                "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            }
            if run
            else None
        ),
    }


@router.get("/transfer-ledger/coverage")
def ledger_coverage(save_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    _save_or_404(db, save_id)
    run = _latest_run(db, save_id)
    if run is None:
        raise HTTPException(status_code=404, detail="尚无账本运行记录")
    return {
        "save_id": save_id,
        "run_key": run.run_key,
        "coverage": json.loads(run.coverage_json or "{}"),
        "evidence": json.loads(run.evidence_json or "{}"),
    }


@router.get("/transfer-ledger/transactions")
def ledger_transactions(
    save_id: int,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    status: str | None = None,
    verification: str | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _save_or_404(db, save_id)
    query = select(Transfer).where(Transfer.fm_save_id == save_id)
    if status:
        query = query.where(Transfer.status == status)
    if verification:
        query = query.where(Transfer.verification_status == verification)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(
        db.scalars(query.order_by(Transfer.transfer_date.desc()).limit(limit).offset(offset))
    )
    return {
        "save_id": save_id,
        "total": int(total),
        "items": [
            {
                "id": row.id,
                "player_uid": row.player_uid,
                "player_name": row.player_name,
                "from_club_uid": row.from_club_uid,
                "from_club_name": row.from_club_name,
                "to_club_uid": row.to_club_uid,
                "to_club_name": row.to_club_name,
                "transfer_type": row.transfer_type,
                "status": row.status,
                "transfer_date": row.transfer_date.isoformat() if row.transfer_date else None,
                "base_fee": row.base_fee,
                "currency": row.currency,
                "verification_status": row.verification_status,
                "terms_status": row.terms_status,
                "learning_eligible": row.learning_eligible,
            }
            for row in rows
        ],
    }


@router.get("/transfer-ledger/transactions/{transfer_id}")
def ledger_transaction_detail(
    transfer_id: int, db: Session = Depends(get_db)
) -> dict[str, Any]:
    transfer = db.get(Transfer, transfer_id)
    if transfer is None:
        raise HTTPException(status_code=404, detail="交易不存在")
    clauses = list(
        db.scalars(
            select(TransferClause).where(TransferClause.transfer_id == transfer.id)
        )
    )
    installments = list(
        db.scalars(
            select(TransferPaymentInstallment).where(
                TransferPaymentInstallment.transfer_id == transfer.id
            )
        )
    )
    outcomes = list(
        db.scalars(
            select(TransferClauseOutcome).where(
                TransferClauseOutcome.transfer_id == transfer.id
            )
        )
    )
    return {
        "transfer": {
            "id": transfer.id,
            "player_uid": transfer.player_uid,
            "player_name": transfer.player_name,
            "from_club_uid": transfer.from_club_uid,
            "to_club_uid": transfer.to_club_uid,
            "transfer_type": transfer.transfer_type,
            "status": transfer.status,
            "raw_status_code": transfer.raw_status_code,
            "transfer_date": transfer.transfer_date.isoformat() if transfer.transfer_date else None,
            "base_fee": transfer.base_fee,
            "currency": transfer.currency,
            "terms_status": transfer.terms_status,
            "verification_status": transfer.verification_status,
            "learning_eligible": transfer.learning_eligible,
        },
        "clauses": [
            {
                "id": row.id,
                "clause_type": row.clause_type,
                "amount": row.amount,
                "percentage": row.percentage,
                "trigger_condition": row.trigger_condition,
                "mandatory": row.mandatory,
                "conditional": row.conditional,
                "verification_status": row.verification_status,
            }
            for row in clauses
        ],
        "installments": [
            {
                "installment_index": row.installment_index,
                "installment_count": row.installment_count,
                "interval_months": row.interval_months,
                "amount": row.amount,
                "due_date": row.due_date.isoformat() if row.due_date else None,
                "status": row.status,
                "schedule_basis": row.schedule_basis,
            }
            for row in installments
        ],
        "outcomes": [
            {
                "trigger_status": row.trigger_status,
                "payment_status": row.payment_status,
                "paid_amount": row.paid_amount,
            }
            for row in outcomes
        ],
    }


@router.post("/transfer-ledger/sync")
def ledger_sync(
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """显式触发一次只读账本同步；只读取当前绑定存档，客户端不能指定路径。"""

    try:
        path = resolve_active_save_path(save)
    except SavePathSecurityError as exc:
        raise HTTPException(
            status_code=403,
            detail={"code": exc.code, "message": exc.public_message},
        ) from exc
    outcome = PassiveTransferSyncSupervisor(db).sync(path)
    return outcome.to_dict()


@router.get("/transfer-ledger/capture-health")
def capture_health(db: Session = Depends(get_db), save: FmSave = Depends(get_active_save)) -> dict[str, Any]:
    """V6.3 采集健康：原始交易永久账本是否仍在捕获、最近一次成功时间与各计数。"""

    from ..models import CaptureHealth, RawTransferObservation
    from ..services.raw_transfer_ledger import health_payload

    row = db.scalar(select(CaptureHealth).where(CaptureHealth.fm_save_id == save.id))
    total = int(
        db.scalar(
            select(func.count())
            .select_from(RawTransferObservation)
            .where(RawTransferObservation.fm_save_id == save.id)
        )
        or 0
    )
    completed = int(
        db.scalar(
            select(func.count())
            .select_from(RawTransferObservation)
            .where(
                RawTransferObservation.fm_save_id == save.id,
                RawTransferObservation.transfer_status == "COMPLETED",
            )
        )
        or 0
    )
    payload = health_payload(row) if row is not None else {"scan_health": "UNKNOWN"}
    payload.update(
        {
            "raw_observation_rows": total,
            "raw_observation_completed": completed,
            "note": "原始交易观测为永久追加账本，不随 FM27 历史窗口清空而删除。",
        }
    )
    return payload
