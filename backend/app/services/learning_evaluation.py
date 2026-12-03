"""V4.4.2 学习效果评估。

只输出有统计意义的指标；样本不足返回 ``INSUFFICIENT_SAMPLE``，不展示“学习完成百分比”。

评估使用真实已完成交易做 leave-one-out 式价格基准对比：
对每笔交易，用同位置、同赛季（不足时放宽到同存档历史）的其它交易中位价作为预测值，
再计算 MAE / MAPE。AI 预测与未验证交易不参与。
"""

from __future__ import annotations

import json
from statistics import median
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..analytics.deals import NON_STAT_TYPES
from ..ingestion.attributes import position_group as position_group_of
from ..models import (
    ClubTransferProfile,
    LearningEvaluation,
    PlayerInstance,
    Transfer,
    TransferClause,
    TransferWindow,
)
from . import market_coverage

MIN_EVAL_SAMPLE = 8


def _store(session: Session, save_id: int, evaluation_type: str, payload: dict[str, Any]) -> LearningEvaluation:
    row = LearningEvaluation(
        fm_save_id=save_id,
        evaluation_type=evaluation_type,
        sample_size=int(payload.get("sample_size") or 0),
        status=str(payload.get("status") or "INSUFFICIENT_SAMPLE"),
        confidence=str(payload.get("confidence") or "none"),
        metrics_json=json.dumps(payload.get("metrics") or {}, ensure_ascii=False, sort_keys=True),
        window_json=json.dumps(payload.get("window") or {}, ensure_ascii=False, sort_keys=True),
        notes=payload.get("notes"),
        algorithm_version="v4.4.2",
    )
    session.add(row)
    session.commit()
    return row


def evaluate_price_model(session: Session, save_id: int) -> dict[str, Any]:
    rows = session.scalars(
        select(Transfer).where(
            Transfer.fm_save_id == save_id,
            Transfer.status == "completed",
            Transfer.effective_fee.is_not(None),
            # 大小写无关，避免历史大写 FREE/LOAN 被当成正式转会参与价格评估。
            func.lower(Transfer.transfer_type).not_in(NON_STAT_TYPES),
        )
    ).all()
    positions = {
        row.id: row.position
        for row in session.scalars(
            select(PlayerInstance).where(PlayerInstance.id.in_([r.player_instance_id for r in rows] or [-1]))
        )
    }
    priced: list[tuple[Transfer, float, str | None]] = []
    for row in rows:
        fee = row.effective_fee if row.effective_fee is not None else row.base_fee
        if fee is None:
            continue
        group = position_group_of(positions.get(row.player_instance_id))
        priced.append((row, float(fee), group))

    by_scope: dict[tuple[str | None, str | None], list[float]] = {}
    for row, fee, group in priced:
        by_scope.setdefault((group, row.season), []).append(fee)
        by_scope.setdefault((group, None), []).append(fee)

    errors: list[float] = []
    pct_errors: list[float] = []
    for row, fee, group in priced:
        pool = [value for value in by_scope.get((group, row.season), []) if value != fee]
        if len(pool) < 3:
            pool = [value for value in by_scope.get((group, None), []) if value != fee]
        if len(pool) < 3:
            continue
        prediction = median(pool)
        errors.append(abs(prediction - fee))
        if fee > 0:
            pct_errors.append(abs(prediction - fee) / fee)

    sample = len(errors)
    payload: dict[str, Any] = {
        "evaluation_type": "price_model",
        "sample_size": sample,
        "status": "OK" if sample >= MIN_EVAL_SAMPLE else "INSUFFICIENT_SAMPLE",
        "confidence": "medium" if sample >= 30 else "low" if sample >= MIN_EVAL_SAMPLE else "none",
        "metrics": {
            "priced_transfers": len(priced),
            "evaluated": sample,
            "mae": round(sum(errors) / sample, 2) if sample else None,
            "mape": round(sum(pct_errors) / len(pct_errors), 4) if pct_errors else None,
            "currency": "mixed" if len({(row.currency or "EUR") for row, _, _ in priced}) > 1 else next(
                ((row.currency or "EUR") for row, _, _ in priced), None
            ),
        },
        "window": {"save_id": save_id},
        "notes": "使用同位置/同赛季其它交易中位价作为预测值；不是模型在线训练结果。",
    }
    _store(session, save_id, "price_model", payload)
    return payload


def evaluate_clause_preferences(session: Session, save_id: int) -> dict[str, Any]:
    rows = session.execute(
        select(TransferClause.clause_type, func.count())
        .where(TransferClause.fm_save_id == save_id)
        .group_by(TransferClause.clause_type)
    ).all()
    total = sum(int(count) for _, count in rows)
    preferences = {str(kind): {"count": int(count), "share": round(int(count) / total, 3)} for kind, count in rows} if total else {}
    payload: dict[str, Any] = {
        "evaluation_type": "clause_preferences",
        "sample_size": total,
        "status": "OK" if total >= MIN_EVAL_SAMPLE else "INSUFFICIENT_SAMPLE",
        "confidence": "low" if total >= MIN_EVAL_SAMPLE else "none",
        "metrics": {"clause_total": total, "distribution": preferences},
        "window": {"save_id": save_id},
        "notes": "条款分布只描述已记录样本；未记录不等于不存在该条款。",
    }
    _store(session, save_id, "clause_preferences", payload)
    return payload


def learning_quality(session: Session, save_id: int) -> dict[str, Any]:
    transfers = int(
        session.scalar(select(func.count()).select_from(Transfer).where(Transfer.fm_save_id == save_id)) or 0
    )
    completed = int(
        session.scalar(
            select(func.count())
            .select_from(Transfer)
            .where(Transfer.fm_save_id == save_id, Transfer.status == "completed")
        )
        or 0
    )
    clauses = int(
        session.scalar(
            select(func.count()).select_from(TransferClause).where(TransferClause.fm_save_id == save_id)
        )
        or 0
    )
    profiles = int(
        session.scalar(
            select(func.count())
            .select_from(ClubTransferProfile)
            .where(ClubTransferProfile.fm_save_id == save_id)
        )
        or 0
    )
    windows = session.scalars(
        select(TransferWindow).where(TransferWindow.fm_save_id == save_id)
    ).all()
    latest_eval = session.scalar(
        select(LearningEvaluation)
        .where(LearningEvaluation.fm_save_id == save_id)
        .order_by(LearningEvaluation.created_at.desc())
        .limit(1)
    )
    return {
        "save_id": save_id,
        "transfers": {
            "discovered": transfers,
            "completed": completed,
            "with_price": completed,
            "evidence": market_coverage.breakdown(session, save_id).payload(),
        },
        "clauses": clauses,
        "club_profiles": profiles,
        "windows": [
            {
                "season_id": window.season_id,
                "window_type": window.window_type,
                "coverage_status": window.coverage_status,
                "scan_status": window.scan_status,
            }
            for window in windows
        ],
        "price_model": (
            json.loads(latest_eval.metrics_json) if latest_eval and latest_eval.evaluation_type == "price_model" else None
        ),
        "sample_sufficient": completed >= MIN_EVAL_SAMPLE,
        "global_complete": False,
        "note": "样本量与覆盖范围如实展示；不能用一个没有统计意义的百分比代表学习完成度。",
    }
