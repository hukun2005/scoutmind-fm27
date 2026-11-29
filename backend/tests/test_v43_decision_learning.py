"""V4.3 Phase 6：决策学习与历史复盘。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.clubs import ClubResolver
from app.models import Club, DecisionRecord, FmSave, PlayerInstance, TransferFeedback
from app.services.decision_learning import (
    adopt_decision,
    decision_history,
    decision_review,
    record_outcome,
    record_from_task,
    record_recommendation,
)
from app.services.manager_career import current_spell, sync_career
from tests.helpers import club_row, import_document, player_row, scan_document


def _import_first_squad(db, save: FmSave, scan_id: str = "p6-import-1") -> int:
    import_document(
        db,
        scan_document(
            scan_id=scan_id,
            clubs=[club_row("C1", "Northbridge United", user_club=True), club_row("C2", "Kingsport City")],
            players=[player_row("P1", "Zhang Wei", ca=150, pa=170, position="ST", age=22)],
        ),
    )
    db.commit()
    instance = db.query(PlayerInstance).filter(PlayerInstance.fm_save_id == save.id).first()
    assert instance is not None
    return instance.id


def _recommendation(db, save: FmSave, instance_id: int, *, task_id: str) -> dict:
    return record_recommendation(
        db,
        save.id,
        task_id=task_id,
        kind="recruitment",
        subject_type="player",
        subject_id=instance_id,
        subject_name="Zhang Wei",
        direction="purchase",
        action="recruitment_recommend",
        confidence="medium",
        recommendation={"summary": "建议签下 Zhang Wei", "confidence_level": "medium"},
    )


def test_record_recommendation_is_idempotent(db, save: FmSave) -> None:
    instance_id = _import_first_squad(db, save)
    first = _recommendation(db, save, instance_id, task_id="task-p6-1")
    second = _recommendation(db, save, instance_id, task_id="task-p6-1")

    assert first["created"] is True
    assert second["created"] is False
    assert len(decision_history(db, save.id)) == 1


def test_adopt_and_outcome_reuses_transfer_feedback(db, save: FmSave) -> None:
    instance_id = _import_first_squad(db, save)
    decision = _recommendation(db, save, instance_id, task_id="task-p6-2")["decision"]

    adopted = adopt_decision(db, save.id, decision["id"])
    assert adopted["updated"] is True
    assert adopted["decision"]["status"] == "adopted"

    result = record_outcome(db, save.id, decision["id"], outcome="completed", amount=25_000_000)
    assert result["decision"]["outcome"] == "completed"
    assert result["decision"]["outcome_amount"] == 25_000_000
    assert result["decision"]["feedback_id"] is not None
    assert result["learning_updated"] is True
    feedback = db.query(TransferFeedback).filter(TransferFeedback.fm_save_id == save.id).all()
    assert len(feedback) == 1 and feedback[0].amount == 25_000_000


def test_completed_without_amount_is_rejected(db, save: FmSave) -> None:
    instance_id = _import_first_squad(db, save)
    decision = _recommendation(db, save, instance_id, task_id="task-p6-3")["decision"]
    adopt_decision(db, save.id, decision["id"])

    with pytest.raises(ValueError, match="有效金额"):
        record_outcome(db, save.id, decision["id"], outcome="completed", amount=None)
    assert db.query(TransferFeedback).filter(TransferFeedback.fm_save_id == save.id).count() == 0


def test_old_spell_decision_cannot_be_adopted(db, save: FmSave) -> None:
    instance_id = _import_first_squad(db, save)
    spell = current_spell(db, save.id)
    assert spell is not None
    decision = record_recommendation(
        db,
        save.id,
        task_id="task-p6-4",
        kind="recruitment",
        subject_type="player",
        subject_id=instance_id,
        direction="purchase",
        career_spell_id=spell["id"],
        recommendation={"summary": "基于旧俱乐部的建议"},
    )["decision"]

    c2 = db.query(Club).filter(Club.fm_save_id == save.id, Club.name == "Kingsport City").one()
    ClubResolver(db, save.id).set_user_club(c2.id, source="manual")
    db.commit()
    sync_career(db, save.id, trigger="club_switch", source="manual")

    with pytest.raises(ValueError, match="已结束"):
        adopt_decision(db, save.id, decision["id"])


def test_review_applies_sample_gate(db, save: FmSave) -> None:
    assert decision_review(db, save.id)["status"] == "insufficient"

    instance_id = _import_first_squad(db, save)
    for index in range(3):
        decision = _recommendation(db, save, instance_id, task_id=f"task-p6-5-{index}")["decision"]
        adopt_decision(db, save.id, decision["id"])

    review = decision_review(db, save.id)
    assert review["status"] == "ready"
    assert review["sample"]["decided"] == 3
    assert review["adoption_rate"] == 1.0
    assert review["completion_rate"] == 0.0
    assert review["warnings"] == [] or all("样本" not in item for item in review["warnings"])


def test_record_from_task_links_spell_and_confidence(db, save: FmSave) -> None:
    _import_first_squad(db, save)
    spell = current_spell(db, save.id)
    task = SimpleNamespace(
        id="11111111-1111-1111-1111-111111111111",
        fm_save_id=save.id,
        conversation_id=None,
        task_type="recruitment",
    )
    report = {
        "final_recommendation": {"summary": "优先补强中锋", "confidence_level": "medium"},
        "orchestrator": {"career_spell": spell},
    }

    result = record_from_task(db, task, report)
    assert result is not None and result["created"] is True
    decision = result["decision"]
    assert decision["task_id"] == task.id
    assert decision["career_spell_id"] == spell["id"]
    assert decision["confidence"] == "medium"
    assert decision["status"] == "proposed"


def test_decision_api_endpoints(client, db, save: FmSave) -> None:
    instance_id = _import_first_squad(db, save)
    decision = _recommendation(db, save, instance_id, task_id="task-p6-api")["decision"]

    listing = client.get("/api/v1/decisions")
    assert listing.status_code == 200
    assert listing.json()["total"] == 1

    adopted = client.post(f"/api/v1/decisions/{decision['id']}/adopt", json={"note": "同意"})
    assert adopted.status_code == 200
    assert adopted.json()["decision"]["status"] == "adopted"

    outcome = client.post(
        f"/api/v1/decisions/{decision['id']}/outcome",
        json={"outcome": "completed", "amount": 18_000_000},
    )
    assert outcome.status_code == 200
    assert outcome.json()["decision"]["outcome"] == "completed"
    assert outcome.json()["decision"]["feedback_id"] is not None

    review = client.get("/api/v1/decisions/review")
    assert review.status_code == 200
    assert review.json()["status"] == "insufficient"  # 只有 1 条已确认样本
    assert review.json()["counts"]["completed"] == 1

    missing = client.post("/api/v1/decisions/999999/adopt")
    assert missing.status_code == 404

    assert db.query(DecisionRecord).filter(DecisionRecord.fm_save_id == save.id).count() == 1
