"""V4.3 Phase 6：决策学习与历史复盘。

闭环：AI 建议（proposed）→ 用户采纳/拒绝（adopted/rejected）→ 真实结果（completed/...）→ 复盘。

边界：

* **只记录真实结果**：``outcome`` 只由用户确认写入，缺失保持 NULL；成交金额未知绝不补 0；
* **复用 transfer_feedback**：球员维度的买卖结果直接调用 ``transfer_director.record_feedback``，
  不另建一套学习数据；``feedback_id`` 指回既有反馈行；
* **区间隔离**：建议绑定当时的 ``career_spell_id``；旧俱乐部任期的建议不能被当作当前建议采纳；
* **样本门槛**：已确认样本少于 3 条时不调整任何策略，复盘状态为 ``insufficient``；
* **幂等**：同一任务/主体/动作/建议由 ``dedupe_key`` 唯一约束兜底。
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import DecisionRecord
from ..services.manager_career import spell_is_current
from ..utils import iso, utcnow

PROPOSED = "proposed"
ADOPTED = "adopted"
REJECTED = "rejected"
EXPIRED = "expired"
DECISION_STATUSES = (PROPOSED, ADOPTED, REJECTED, EXPIRED)

#: 与既有学习层一致的结果枚举，避免两套词表。
OUTCOMES = ("completed", "rejected", "cancelled", "negotiating", "unknown")
MIN_DECIDED_SAMPLE = 3


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _dedupe_key(
    save_id: int,
    *,
    task_id: str | None,
    kind: str,
    subject_type: str,
    subject_id: int | None,
    action: str | None,
    recommendation: dict[str, Any] | None,
) -> str:
    raw = "|".join(
        [
            str(save_id),
            task_id or "",
            kind,
            subject_type,
            "" if subject_id is None else str(subject_id),
            action or "",
            _canonical(recommendation or {}),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _serialize(row: DecisionRecord) -> dict[str, Any]:
    return {
        "id": row.id,
        "save_id": row.fm_save_id,
        "task_id": row.task_id,
        "conversation_id": row.conversation_id,
        "career_spell_id": row.career_spell_id,
        "kind": row.kind,
        "subject_type": row.subject_type,
        "subject_id": row.subject_id,
        "subject_name": row.subject_name,
        "direction": row.direction,
        "action": row.action,
        "confidence": row.confidence,
        "status": row.status,
        "outcome": row.outcome,
        "outcome_amount": row.outcome_amount,
        "feedback_id": row.feedback_id,
        "note": row.note,
        "recommendation": json.loads(row.recommendation_json or "{}"),
        "adopted_at": iso(row.adopted_at) if row.adopted_at else None,
        "outcome_at": iso(row.outcome_at) if row.outcome_at else None,
        "created_at": iso(row.created_at),
        "source": row.source,
    }


def record_recommendation(
    session: Session,
    save_id: int,
    *,
    task_id: str | None = None,
    conversation_id: int | None = None,
    career_spell_id: int | None = None,
    kind: str = "general",
    subject_type: str = "general",
    subject_id: int | None = None,
    subject_name: str | None = None,
    direction: str | None = None,
    action: str | None = None,
    confidence: str | None = None,
    recommendation: dict[str, Any] | None = None,
    source: str = "agent",
) -> dict[str, Any]:
    """记录一条 AI 建议（幂等）；重复记录返回已有行。"""
    key = _dedupe_key(
        save_id,
        task_id=task_id,
        kind=kind,
        subject_type=subject_type,
        subject_id=subject_id,
        action=action,
        recommendation=recommendation,
    )
    existing = session.scalar(select(DecisionRecord).where(DecisionRecord.dedupe_key == key))
    if existing is not None:
        return {"created": False, "decision": _serialize(existing)}
    row = DecisionRecord(
        fm_save_id=save_id,
        task_id=task_id,
        conversation_id=conversation_id,
        career_spell_id=career_spell_id,
        kind=kind,
        subject_type=subject_type,
        subject_id=subject_id,
        subject_name=subject_name,
        direction=direction,
        action=action,
        confidence=confidence,
        recommendation_json=_canonical(recommendation or {}),
        status=PROPOSED,
        source=source,
        dedupe_key=key,
    )
    session.add(row)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = session.scalar(select(DecisionRecord).where(DecisionRecord.dedupe_key == key))
        if existing is None:
            raise
        return {"created": False, "decision": _serialize(existing)}
    session.refresh(row)
    return {"created": True, "decision": _serialize(row)}


def _decision_or_404(session: Session, save_id: int, decision_id: int) -> DecisionRecord:
    row = session.get(DecisionRecord, decision_id)
    if row is None or row.fm_save_id != save_id:
        raise ValueError("决策记录不存在")
    return row


def adopt_decision(
    session: Session,
    save_id: int,
    decision_id: int,
    *,
    note: str | None = None,
) -> dict[str, Any]:
    """标记用户采纳；旧俱乐部任期的建议必须重新分析后才能采纳。"""
    row = _decision_or_404(session, save_id, decision_id)
    if row.status != PROPOSED:
        return {"updated": False, "reason": f"当前状态为 {row.status}，不重复采纳", "decision": _serialize(row)}
    if row.career_spell_id is not None and spell_is_current(session, save_id, row.career_spell_id) is False:
        raise ValueError("该建议基于已结束的俱乐部任期，请重新分析后再采纳")
    row.status = ADOPTED
    row.adopted_at = utcnow()
    if note:
        row.note = note[:256]
    session.commit()
    session.refresh(row)
    return {"updated": True, "decision": _serialize(row)}


def record_outcome(
    session: Session,
    save_id: int,
    decision_id: int,
    *,
    outcome: str,
    amount: float | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """记录真实结果；球员维度复用 ``transfer_feedback``，未知金额保持 NULL。"""
    if outcome not in OUTCOMES:
        raise ValueError("不支持的结果类型")
    if outcome == "completed" and (amount is None or float(amount) <= 0):
        raise ValueError("真实成交必须提供有效金额")
    row = _decision_or_404(session, save_id, decision_id)

    feedback_id = row.feedback_id
    feedback_payload: dict[str, Any] | None = None
    if row.subject_type == "player" and row.subject_id is not None and row.direction:
        from . import transfer_director

        feedback_payload = transfer_director.record_feedback(
            session,
            save_id=save_id,
            instance_id=row.subject_id,
            direction=row.direction,
            outcome=outcome,
            amount=amount,
            offer_id=None,
            negotiation_id=None,
            note=note,
            source="decision_tracking",
        )
        feedback_id = feedback_payload.get("feedback_id")

    row.status = ADOPTED if outcome == "completed" else REJECTED
    if row.adopted_at is None:
        row.adopted_at = utcnow()
    row.outcome = outcome
    row.outcome_amount = amount
    row.feedback_id = feedback_id
    row.outcome_at = utcnow()
    if note:
        row.note = note[:256]
    session.commit()
    session.refresh(row)
    return {
        "decision": _serialize(row),
        "feedback": feedback_payload,
        "learning_updated": bool((feedback_payload or {}).get("learning_updated")),
    }


def decision_history(session: Session, save_id: int, limit: int = 50) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(DecisionRecord)
        .where(DecisionRecord.fm_save_id == save_id)
        .order_by(DecisionRecord.created_at.desc(), DecisionRecord.id.desc())
        .limit(limit)
    )
    return [_serialize(row) for row in rows]


def _rate(part: int, total: int) -> float | None:
    return round(part / total, 3) if total else None


def decision_review(session: Session, save_id: int) -> dict[str, Any]:
    """历史复盘：采纳率、真实结果分布与按置信度分层的表现。"""
    rows = list(session.scalars(select(DecisionRecord).where(DecisionRecord.fm_save_id == save_id)))
    status_counts = Counter(row.status for row in rows)
    outcome_counts = Counter(row.outcome for row in rows if row.outcome)
    adopted = status_counts.get(ADOPTED, 0)
    rejected = status_counts.get(REJECTED, 0)
    decided = adopted + rejected
    completed = outcome_counts.get("completed", 0)
    pending = status_counts.get(PROPOSED, 0)

    by_confidence: dict[str, dict[str, Any]] = {}
    for level in ("low", "medium", "high"):
        bucket = [row for row in rows if (row.confidence or "none") == level]
        bucket_adopted = sum(1 for row in bucket if row.status == ADOPTED)
        bucket_completed = sum(1 for row in bucket if row.outcome == "completed")
        if bucket:
            by_confidence[level] = {
                "total": len(bucket),
                "adopted": bucket_adopted,
                "completed": bucket_completed,
                "adoption_rate": _rate(bucket_adopted, len(bucket)),
                "completion_rate": _rate(bucket_completed, len(bucket)),
            }

    amounts = [float(row.outcome_amount) for row in rows if row.outcome == "completed" and row.outcome_amount]
    sufficient = decided >= MIN_DECIDED_SAMPLE
    warnings: list[str] = []
    if not sufficient:
        warnings.append(f"已确认样本 {decided} 条，少于 {MIN_DECIDED_SAMPLE} 条，暂不调整任何策略权重")
    if pending:
        warnings.append(f"{pending} 条建议尚未采纳或未记录结果，未计入统计")
    return {
        "save_id": save_id,
        "status": "ready" if sufficient else "insufficient",
        "sample": {
            "total": len(rows),
            "decided": decided,
            "min_required": MIN_DECIDED_SAMPLE,
            "sufficient": sufficient,
        },
        "counts": {
            "proposed": pending,
            "adopted": adopted,
            "rejected": rejected,
            "completed": completed,
            "outcomes": dict(outcome_counts),
        },
        "adoption_rate": _rate(adopted, decided),
        "completion_rate": _rate(completed, decided),
        "average_completed_amount": round(sum(amounts) / len(amounts), 2) if amounts else None,
        "by_confidence": by_confidence,
        "warnings": warnings,
        "policy": "只统计用户确认的真实结果；未知金额保持 NULL，不补 0，不按未确认建议调整策略",
    }


def record_from_task(session: Session, task: Any, report: dict[str, Any]) -> dict[str, Any] | None:
    """任务完成时落一条建议记录；无最终建议或失败时返回 None。"""
    final = report.get("final_recommendation") if isinstance(report, dict) else None
    if not isinstance(final, dict) or not final.get("summary"):
        return None
    orchestrator = report.get("orchestrator") if isinstance(report.get("orchestrator"), dict) else {}
    spell = orchestrator.get("career_spell") if isinstance(orchestrator.get("career_spell"), dict) else {}
    return record_recommendation(
        session,
        int(task.fm_save_id),
        task_id=str(task.id),
        conversation_id=task.conversation_id,
        career_spell_id=spell.get("id"),
        kind=str(task.task_type or "general"),
        action=str(task.task_type or "general"),
        confidence=str(final.get("confidence_level") or "none"),
        recommendation=final,
        source="orchestrator",
    )
