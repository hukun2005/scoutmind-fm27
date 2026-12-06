from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FmSave, Transfer, TransferLearningEvent, TransferWindow
from app.services import registration_history, transfer_learning, transfer_windows
from app.services.registration_history import RegistrationMove, RegistrationWindow


def _player(**overrides: object) -> SimpleNamespace:
    values = dict(
        uid="2000000001",
        name="Test Player",
        club_uid="618",
        club_name="Brighton",
        club_join_date=date(2025, 7, 15),
        age=24,
        on_loan=False,
        loan_start=None,
        loan_parent_club_name=None,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


WINDOWS = [
    RegistrationWindow("SUMMER", "2025/26", date(2025, 6, 14), date(2025, 9, 1)),
    RegistrationWindow("WINTER", "2025/26", date(2026, 1, 1), date(2026, 2, 2)),
]


def test_collect_moves_keeps_real_join_dates_and_marks_loans() -> None:
    players = [
        _player(),
        _player(
            uid="2000000002",
            name="Loan Player",
            club_join_date=date(2026, 1, 10),
            on_loan=True,
            loan_start=date(2026, 1, 10),
            loan_parent_club_name="Parent FC",
        ),
        _player(uid="2000000003", name="Outside Window", club_join_date=date(2026, 5, 1)),
        _player(uid="2000000004", name="Too Old", age=50),
        _player(uid="2000000005", name="No Club", club_name=None),
    ]
    moves = registration_history.collect_moves_from_players(players, WINDOWS)
    assert [move.player_uid for move in moves] == ["2000000001", "2000000002"]
    assert moves[0].move_type == "UNKNOWN"
    assert moves[0].window_type == "SUMMER"
    assert moves[1].move_type == "LOAN"
    assert moves[1].loan_from_club_name == "Parent FC"
    assert moves[0].source_record_id.startswith("cj-")


def test_registration_import_is_partial_and_never_learning_eligible(
    db: Session, save: FmSave, monkeypatch
) -> None:
    move = RegistrationMove(
        player_uid="2000000001",
        player_name="Test Player",
        to_club_uid="618",
        to_club_name="Brighton",
        move_date=date(2025, 7, 15),
        move_type="UNKNOWN",
        window_type="SUMMER",
        season_id="2025/26",
    )
    monkeypatch.setattr(
        registration_history, "collect_moves_from_save", lambda *_args, **_kwargs: [move]
    )
    counts = registration_history.import_registration_history(
        db,
        fm_save_id=save.id,
        save_path="unused.fm",
        windows=[WINDOWS[0]],
        game_date=date(2026, 8, 17),
    )
    db.commit()
    assert counts == {"created": 1, "existing": 0, "duplicates": 0}
    row = db.scalar(select(Transfer).where(Transfer.fm_save_id == save.id))
    assert row is not None
    assert row.source == "fm27_club_join"
    assert row.verification_status == "PARTIALLY_VERIFIED"
    assert row.learning_eligible is False
    assert row.base_fee is None
    assert row.transfer_type == "UNKNOWN"

    again = registration_history.import_registration_history(
        db,
        fm_save_id=save.id,
        save_path="unused.fm",
        windows=[WINDOWS[0]],
        game_date=date(2026, 8, 17),
    )
    assert again == {"created": 0, "existing": 1, "duplicates": 0}


def test_backfill_event_window_evidence_adds_window_and_version(
    db: Session, save: FmSave
) -> None:
    window = TransferWindow(
        fm_save_id=save.id,
        season_id="2026/27",
        window_type="SUMMER",
        start_date=date(2026, 6, 14),
        end_date=date(2026, 9, 1),
        source="reference_policy",
    )
    event = TransferLearningEvent(
        fm_save_id=save.id,
        event_key="window-evidence-1",
        event_type="TRANSFER_COMPLETED",
        verification_status="CONFIRMED",
        learning_eligible=True,
        source="fm27_transfer_man",
        game_date=date(2026, 7, 15),
        evidence_json='{"transfer_id": 1, "source_record_id": "tm-1"}',
    )
    db.add_all([window, event])
    db.commit()
    assert transfer_learning.backfill_event_window_evidence(db, save.id) == 1
    db.commit()
    evidence = __import__("json").loads(event.evidence_json)
    assert evidence["window_id"] == window.id
    assert evidence["season_id"] == "2026/27"
    assert evidence["window_type"] == "SUMMER"
    assert evidence["learning_version"] == "v6.1"


def test_learning_windows_keep_historical_summer_and_current_summer(
    db: Session, save: FmSave
) -> None:
    windows = transfer_windows.ensure_learning_windows(
        db,
        save.id,
        date(2026, 8, 17),
        country="England",
        trusted_game_date=True,
    )
    seasons = {(window.window_type, window.season_id) for window in windows}
    assert ("SUMMER", "2025/26") in seasons
    assert ("WINTER", "2025/26") in seasons
    assert ("SUMMER", "2026/27") in seasons
