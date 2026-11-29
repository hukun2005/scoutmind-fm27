"""V4.3 Phase 5：经理识别与俱乐部切换。"""

from __future__ import annotations

import json

from app.clubs import ClubResolver
from app.models import Club, FmSave, SaveEvidence
from app.services.manager_career import (
    career_history,
    career_status,
    current_spell,
    spell_is_current,
    sync_career,
)
from app.services.squad_diagnostics import capture_diagnostic, latest_diagnostic
from tests.helpers import club_row, import_document, player_row, scan_document


def _import_first_squad(db, save: FmSave, scan_id: str = "p5-import-1") -> None:
    import_document(
        db,
        scan_document(
            scan_id=scan_id,
            clubs=[club_row("C1", "Northbridge United", user_club=True), club_row("C2", "Kingsport City")],
            players=[player_row("P1", "Zhang Wei", ca=150, pa=170, position="ST", age=22)],
        ),
    )
    db.commit()


def _club(db, save: FmSave, name: str) -> Club:
    return db.query(Club).filter(Club.fm_save_id == save.id, Club.name == name).one()


def _switch(db, save: FmSave, club: Club) -> None:
    ClubResolver(db, save.id).set_user_club(club.id, source="manual")
    db.commit()


def test_import_opens_spell_and_marks_manager_blocked(db, save: FmSave) -> None:
    _import_first_squad(db, save)

    history = career_history(db, save.id)
    assert len(history) == 1
    spell = history[0]
    assert spell["club_name"] == "Northbridge United"
    assert spell["manager_name"] is None
    assert spell["manager_status"] == "unknown"
    assert spell["confidence"] == "none"
    assert spell["is_current"] is True

    status = career_status(db, save.id)
    assert status["club_status"] == "resolved"
    assert status["manager_verdict"] == "blocked"
    assert status["blocked_reasons"][0]["code"] == "manager_identity_unknown"
    assert status["switch_count"] == 0


def test_repeated_import_same_club_does_not_add_spell(db, save: FmSave) -> None:
    _import_first_squad(db, save, scan_id="p5-repeat-1")
    _import_first_squad(db, save, scan_id="p5-repeat-2")

    assert len(career_history(db, save.id)) == 1
    assert sync_career(db, save.id, trigger="import")["action"] == "unchanged"


def test_club_switch_a_b_a_keeps_three_spells(db, save: FmSave) -> None:
    _import_first_squad(db, save)
    c1 = _club(db, save, "Northbridge United")
    c2 = _club(db, save, "Kingsport City")

    _switch(db, save, c2)
    first_switch = sync_career(db, save.id, trigger="club_switch", source="manual")
    assert first_switch["action"] == "switched"
    assert first_switch["spell"]["club_id"] == c2.id
    assert first_switch["previous_spell"]["club_id"] == c1.id

    _switch(db, save, c1)
    second_switch = sync_career(db, save.id, trigger="club_switch", source="manual")
    assert second_switch["action"] == "switched"

    history = career_history(db, save.id)
    assert len(history) == 3
    assert [item["club_name"] for item in reversed(history)] == [
        "Northbridge United",
        "Kingsport City",
        "Northbridge United",
    ]
    assert history[0]["is_current"] is True
    assert history[1]["is_current"] is False and history[2]["is_current"] is False
    assert history[1]["end_observed_at"] is not None
    # 旧任务/旧诊断绑定的第一段区间已经失效，不能覆盖新俱乐部。
    assert spell_is_current(db, save.id, history[2]["id"]) is False
    assert spell_is_current(db, save.id, history[0]["id"]) is True


def test_manager_name_from_reader_evidence_updates_spell(db, save: FmSave) -> None:
    _import_first_squad(db, save)
    db.add(
        SaveEvidence(
            save_identity_id=1,
            fm_save_id=save.id,
            evidence_type="reader_identity",
            evidence_source="reader",
            evidence_hash="manager-evidence-1",
            confidence="low",
            metadata_json=json.dumps({"detail": {"manager_name": "Alex Chen"}}, ensure_ascii=False),
        )
    )
    db.commit()

    result = sync_career(db, save.id, trigger="import")
    assert result["action"] == "manager_updated"
    spell = current_spell(db, save.id)
    assert spell["manager_name"] == "Alex Chen"
    assert spell["manager_status"] == "known"

    status = career_status(db, save.id)
    assert status["manager_verdict"] == "resolved"
    assert status["manager"]["name"] == "Alex Chen"


def test_club_switch_invalidates_diagnostic_inputs(db, save: FmSave) -> None:
    _import_first_squad(db, save)
    baseline = latest_diagnostic(db, save.id)
    assert baseline is not None
    assert baseline["inputs"]["career_spell_id"] is not None

    _switch(db, save, _club(db, save, "Kingsport City"))
    sync_career(db, save.id, trigger="club_switch", source="manual")

    captured = capture_diagnostic(db, save.id, trigger="club_switch")
    assert captured["created"] is True
    assert captured["snapshot"]["inputs"]["career_spell_id"] != baseline["inputs"]["career_spell_id"]
    assert captured["snapshot"]["payload"]["club"]["name"] == "Kingsport City"


def test_career_api_reports_status_and_accepts_manager(client, db, save: FmSave) -> None:
    _import_first_squad(db, save)

    response = client.get("/api/v1/squad/career")
    assert response.status_code == 200
    body = response.json()
    assert body["status"]["current_spell"]["club_name"] == "Northbridge United"
    assert body["status"]["manager_verdict"] == "blocked"
    assert len(body["history"]) == 1

    synced = client.post("/api/v1/squad/career/sync", params={"manager_name": "Alex Chen"})
    assert synced.status_code == 200
    assert synced.json()["spell"]["manager_name"] == "Alex Chen"
    assert synced.json()["spell"]["manager_status"] == "known"
