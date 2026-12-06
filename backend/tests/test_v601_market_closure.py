"""V6.0.1 初始窗口收口：严格窗口、可信存档日期、每存档初始化与真实来源计数。"""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FmSave, Transfer, TransferWindow
from app.services import market_coverage, market_initialization, transfer_learning, transfer_windows
from app.services.fm27_transfer_forensics.schema_registry import SchemaGateError, resolve_profile


def _transfer(save_id: int, record: str = "v601-1") -> Transfer:
    return Transfer(
        fm_save_id=save_id,
        source_record_id=record,
        player_name="Test Player",
        from_club_name="Club A",
        to_club_name="Club B",
        transfer_type="permanent",
        status="completed",
        transfer_date=date(2026, 7, 15),
        season="2026/27",
        currency="EUR",
        base_fee=1_000_000,
        effective_fee=1_000_000,
        source="fm27_transfer_man",
        source_id=None,
        confidence=0.9,
        learning_eligible=True,
    )


def test_recent_completed_windows_exclude_open_window() -> None:
    specs = transfer_windows.derive_recent_windows(
        date(2026, 8, 1), country="England", include_open=False
    )
    assert {spec.window_type for spec in specs} == {"SUMMER", "WINTER"}
    assert all(spec.end_date is not None and spec.end_date < date(2026, 8, 1) for spec in specs)
    assert all(spec.status == transfer_windows.WINDOW_HISTORICAL for spec in specs)


def test_unknown_scope_never_gets_guessed_dates() -> None:
    specs = transfer_windows.derive_recent_windows(date(2026, 10, 1), country="Atlantis")
    assert all(spec.start_date is None and spec.end_date is None for spec in specs)
    assert all(spec.status == transfer_windows.WINDOW_DATE_UNKNOWN for spec in specs)


def test_winter_window_season_matches_football_season_label() -> None:
    specs = transfer_windows.derive_recent_windows(
        date(2027, 8, 24), country="England", include_open=False
    )
    winter = next(spec for spec in specs if spec.window_type == "WINTER")
    assert winter.start_date == date(2027, 1, 1)
    assert winter.end_date == date(2027, 2, 2)
    # 2027-01 属于 2026/27 赛季，标签必须与 season_for_date() 一致。
    assert winter.season_id == transfer_windows.season_for_date(winter.start_date)


def test_stale_winter_label_is_repaired_in_place(db: Session, save: FmSave) -> None:
    stale = TransferWindow(
        fm_save_id=save.id,
        season_id="2027/28",
        window_type="WINTER",
        start_date=date(2027, 1, 1),
        end_date=date(2027, 2, 2),
    )
    db.add(stale)
    db.flush()
    transfer_windows.ensure_windows(
        db,
        save.id,
        date(2027, 8, 24),
        country="England",
        include_open=False,
        trusted_game_date=True,
    )
    db.flush()
    winter_rows = list(
        db.scalars(
            select(TransferWindow).where(
                TransferWindow.fm_save_id == save.id,
                TransferWindow.window_type == "WINTER",
            )
        )
    )
    assert len(winter_rows) == 1
    assert winter_rows[0].id == stale.id
    assert winter_rows[0].season_id == "2026/27"


def test_trusted_save_date_is_used_for_windows(db: Session, save: FmSave) -> None:
    windows = transfer_windows.ensure_windows(
        db,
        save.id,
        date(2026, 10, 1),
        country="England",
        include_open=False,
        trusted_game_date=True,
    )
    assert all(window.start_date and window.end_date for window in windows)
    assert all("SAVE_VERIFIED_GAME_DATE" in (window.evidence_json or "") for window in windows)
    db.flush()


def test_initialization_is_per_save_and_completed_is_not_rescanned(
    db: Session, save: FmSave
) -> None:
    other = FmSave(
        user_id=save.user_id,
        name="另一个存档",
        game_version="27.0",
        game_build="test",
        is_active=False,
    )
    db.add(other)
    db.flush()
    market_initialization._write_initialization_state(
        db,
        save.id,
        {
            "save_id": save.id,
            "status": market_initialization.INIT_COMPLETED,
            "windows": [{"window_type": "SUMMER", "start_date": "2026-06-01"}],
            "completed_at": "2026-10-01T00:00:00",
            "transfer_counts": {},
            "learning_version": "test",
            "quality": {},
            "reason": None,
        },
    )
    db.flush()

    assert market_initialization.initialization_state(db, save.id)["status"] == "COMPLETED"
    assert market_initialization.initialization_state(db, other.id)["status"] == "NOT_STARTED"

    report = market_initialization.initialize_market(db, save.id)
    assert report["skipped"] is True
    assert report["status"] == "COMPLETED"


def test_fm27_2711_schema36_profile_is_registered() -> None:
    profile = resolve_profile("27.1.1+2511875", 36)
    assert profile.section_schema == 36
    assert profile.is_verified
    assert profile.verified_rows == 21608
    with pytest.raises(SchemaGateError):
        resolve_profile("27.1.9+9999999", 36)


def test_incremental_learning_keeps_initialization_state(db: Session, save: FmSave) -> None:
    market_initialization._write_initialization_state(
        db,
        save.id,
        {
            "save_id": save.id,
            "status": market_initialization.INIT_COMPLETED,
            "windows": [],
            "completed_at": "2026-10-01T00:00:00",
            "transfer_counts": {},
            "learning_version": "test",
            "quality": {},
            "reason": None,
        },
    )
    db.flush()
    transfer_learning.process_incremental(db, save.id)
    db.commit()
    assert market_initialization.initialization_state(db, save.id)["status"] == "COMPLETED"


def test_window_state_counts_records_per_window(db: Session, save: FmSave) -> None:
    db.add(_transfer(save.id))
    db.flush()
    windows = transfer_windows.ensure_windows(
        db,
        save.id,
        date(2026, 10, 1),
        country="England",
        include_open=False,
        trusted_game_date=True,
    )
    state = market_initialization.record_passive_window_state(
        db, save.id, windows, game_date=date(2026, 10, 1), source="test"
    )
    summer = next(row for row in state["windows"] if row["window_type"] == "SUMMER")
    assert summer["discovered"] == 1
    assert summer["learning_eligible"] == 1
    assert state["status"] == "PARTIAL"


def test_real_ledger_source_counts_as_auto_capture(db: Session, save: FmSave) -> None:
    db.add(_transfer(save.id))
    db.flush()
    evidence = market_coverage.breakdown(db, save.id)
    assert evidence.auto_captured == 1
    assert evidence.imported == 0
    assert evidence.verified == 1
