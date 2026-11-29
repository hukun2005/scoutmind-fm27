"""V4.3 Phase 4：阵容诊断快照、导入触发与增量去重。"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models import FmSave
from app.services.squad_diagnostics import (
    capture_diagnostic,
    diagnosis_history,
    diagnosis_status,
    latest_diagnostic,
)
from tests.helpers import club_row, import_document, player_row, scan_document


def _seed_club_players(db, save: FmSave, *, extra_user_player: bool = False, other_club_player: bool = False) -> None:
    players = [
        player_row("P1", "Zhang Wei", ca=150, pa=170, position="ST", age=22),
        player_row("P2", "Li Ming", ca=120, pa=150, position="CB", age=27),
    ]
    if extra_user_player:
        players.append(player_row("P3", "Wang Lei", ca=135, pa=160, position="CM", age=24))
    if other_club_player:
        players.append(player_row("P4", "Other Player", ca=130, pa=150, position="CM", age=25, club_uid="C2"))
    document = scan_document(
        scan_id=f"v43-diag-{save.id}-{len(players)}-{int(extra_user_player)}-{int(other_club_player)}",
        clubs=[club_row("C1", "Northbridge United", user_club=True), club_row("C2", "Kingsport City")],
        players=players,
    )
    import_document(db, document)
    db.commit()


def test_capture_creates_baseline_and_skips_unchanged(db, save: FmSave) -> None:
    first = capture_diagnostic(db, save.id, trigger="manual")
    assert first["created"] is True
    snapshot = first["snapshot"]
    assert snapshot["confidence"] == "low"
    assert snapshot["payload"]["data_gaps"], "没有俱乐部时必须显式给出数据缺口"
    assert first["changes"]["initial"] is True

    second = capture_diagnostic(db, save.id, trigger="scheduled")
    assert second["created"] is False
    assert second["changed"] is False
    assert len(diagnosis_history(db, save.id)) == 1


def test_import_triggers_capture_and_reports_diff(db, save: FmSave) -> None:
    # 先建立空基线，再导入真实阵容：导入钩子应自动写第二条快照。
    baseline = capture_diagnostic(db, save.id, trigger="manual")
    assert baseline["created"] is True

    _seed_club_players(db, save)

    history = diagnosis_history(db, save.id)
    assert len(history) == 2
    latest = history[0]
    assert latest["trigger"] == "import"
    assert latest["payload"]["squad_size"] == 2
    assert latest["payload"]["game_date"] == "2026-11-01"
    assert latest["changes"]["initial"] is False
    assert "structure" in latest["changes"]["changed_sections"]

    status = diagnosis_status(db, save.id)
    assert status["has_baseline"] is True
    assert status["stale"] is False
    assert status["last_analyzed_at"] == latest["captured_at"]


def test_unrelated_club_import_does_not_create_snapshot(db, save: FmSave) -> None:
    _seed_club_players(db, save)
    before = len(diagnosis_history(db, save.id))

    # 只有其他俱乐部（C2）的球员变化，不影响本队阵容结论。
    _seed_club_players(db, save, other_club_player=True)

    assert len(diagnosis_history(db, save.id)) == before


def test_new_user_player_updates_diagnosis(db, save: FmSave) -> None:
    _seed_club_players(db, save)
    before = latest_diagnostic(db, save.id)
    assert before is not None and before["payload"]["squad_size"] == 2

    _seed_club_players(db, save, extra_user_player=True)

    after = latest_diagnostic(db, save.id)
    assert after is not None and after["payload"]["squad_size"] == 3
    assert after["changes"]["initial"] is False
    assert "structure" in after["changes"]["changed_sections"]


def test_diagnostics_api_endpoints(client, db, save: FmSave) -> None:
    empty = client.get("/api/v1/squad/diagnostics")
    assert empty.status_code == 200
    assert empty.json()["status"]["has_baseline"] is False

    captured = client.post("/api/v1/squad/diagnostics/capture", params={"trigger": "manual"})
    assert captured.status_code == 200
    assert captured.json()["created"] is True

    latest = client.get("/api/v1/squad/diagnostics")
    assert latest.status_code == 200
    assert latest.json()["status"]["has_baseline"] is True
    assert latest.json()["latest"]["payload"]["algorithm_version"]

    history = client.get("/api/v1/squad/diagnostics/history", params={"limit": 5})
    assert history.status_code == 200
    assert history.json()["total"] == 1
