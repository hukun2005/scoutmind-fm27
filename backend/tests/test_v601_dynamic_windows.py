"""V6.0.1 动态历史窗口选择、每窗口批次与存档隔离回归。"""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FmSave, Transfer
from app.services import market_initialization, transfer_windows


@pytest.mark.parametrize(
    ("game_date", "summer_season", "summer_start", "summer_end", "winter_season", "winter_start", "winter_end"),
    [
        # 2026 夏窗开放：最近已结束夏窗是 2025/26；冬窗同赛季已结束。
        (date(2026, 7, 1), "2025/26", date(2025, 6, 14), date(2025, 9, 1), "2025/26", date(2026, 1, 1), date(2026, 2, 2)),
        (date(2026, 8, 15), "2025/26", date(2025, 6, 14), date(2025, 9, 1), "2025/26", date(2026, 1, 1), date(2026, 2, 2)),
        # 2026 夏窗已结束：夏窗切到 2026/27；冬窗仍是最近结束的 2025/26。
        (date(2026, 10, 1), "2026/27", date(2026, 6, 14), date(2026, 9, 1), "2025/26", date(2026, 1, 1), date(2026, 2, 2)),
        # 2027 冬窗开放：冬窗不选当前窗口，仍是 2025/26。
        (date(2027, 1, 15), "2026/27", date(2026, 6, 14), date(2026, 9, 1), "2025/26", date(2026, 1, 1), date(2026, 2, 2)),
        # 2027 冬窗结束：冬窗切到 2026/27。
        (date(2027, 3, 1), "2026/27", date(2026, 6, 14), date(2026, 9, 1), "2026/27", date(2027, 1, 1), date(2027, 2, 2)),
        (date(2027, 7, 1), "2026/27", date(2026, 6, 14), date(2026, 9, 1), "2026/27", date(2027, 1, 1), date(2027, 2, 2)),
        # 结束日当天仍属于开放窗口（既有语义），因此夏窗仍取 2026/27。
        (date(2027, 9, 1), "2026/27", date(2026, 6, 14), date(2026, 9, 1), "2026/27", date(2027, 1, 1), date(2027, 2, 2)),
        # 结束后一天切到 2027/28。
        (date(2027, 9, 2), "2027/28", date(2027, 6, 14), date(2027, 9, 1), "2026/27", date(2027, 1, 1), date(2027, 2, 2)),
        (date(2027, 11, 1), "2027/28", date(2027, 6, 14), date(2027, 9, 1), "2026/27", date(2027, 1, 1), date(2027, 2, 2)),
    ],
)
def test_selection_matrix_for_england(
    game_date: str | date,
    summer_season: str,
    summer_start: date,
    summer_end: date,
    winter_season: str,
    winter_start: date,
    winter_end: date,
) -> None:
    result = transfer_windows.select_historical_windows(
        1, game_date, country="England", league="Premier League"
    )
    assert result["status"] == transfer_windows.SELECTION_SELECTED
    assert result["selection_rule_version"] == transfer_windows.SELECTION_RULE_VERSION
    assert result["selection_timestamp"]
    summer = result["latest_completed_summer_window"]
    winter = result["latest_completed_winter_window"]
    assert summer["season_id"] == summer_season
    assert summer["start_date"] == summer_start.isoformat()
    assert summer["end_date"] == summer_end.isoformat()
    assert summer["completion_status"] == transfer_windows.SELECTION_COMPLETED
    assert winter["season_id"] == winter_season
    assert winter["start_date"] == winter_start.isoformat()
    assert winter["end_date"] == winter_end.isoformat()


def test_unverified_date_and_unknown_rule_are_distinct() -> None:
    unverified = transfer_windows.select_historical_windows(1, None, country="England")
    assert unverified["status"] == transfer_windows.DATE_UNVERIFIED
    assert unverified["latest_completed_summer_window"] is None
    assert unverified["latest_completed_winter_window"] is None
    assert unverified["summer"]["status"] == transfer_windows.DATE_UNVERIFIED
    assert unverified["winter"]["status"] == transfer_windows.DATE_UNVERIFIED
    assert unverified["evidence_source"] == transfer_windows.SOURCE_UNKNOWN

    unknown = transfer_windows.select_historical_windows(
        1, date(2026, 10, 1), country="Atlantis"
    )
    assert unknown["status"] == transfer_windows.WINDOW_RULE_UNKNOWN
    assert unknown["latest_completed_summer_window"] is None
    assert unknown["latest_completed_winter_window"] is None
    assert unknown["summer"]["status"] == transfer_windows.WINDOW_RULE_UNKNOWN
    assert unknown["winter"]["status"] == transfer_windows.WINDOW_RULE_UNKNOWN
    assert unknown["evidence_source"] == transfer_windows.SOURCE_DEFAULT_REFERENCE


def test_window_rules_differ_by_country() -> None:
    spain = transfer_windows.select_historical_windows(
        1, date(2026, 10, 1), country_id=170, league_id="LaLiga"
    )
    china = transfer_windows.select_historical_windows(
        1, date(2026, 10, 1), country="China"
    )
    assert spain["latest_completed_summer_window"]["start_date"] == "2026-07-01"
    assert spain["latest_completed_winter_window"]["start_date"] == "2026-01-02"
    assert spain["summer"]["country_id"] == 170
    assert spain["summer"]["league_id"] == "LaLiga"
    assert spain["winter"]["country_id"] == 170
    assert china["latest_completed_summer_window"]["start_date"] == "2026-06-20"
    assert china["latest_completed_summer_window"]["end_date"] == "2026-07-31"
    assert china["latest_completed_winter_window"]["end_date"] == "2026-02-28"


def _transfer(save_id: int, record: str, when: date, **overrides: object) -> Transfer:
    payload: dict[str, object] = dict(
        fm_save_id=save_id,
        source_record_id=record,
        player_name="窗口球员",
        from_club_name="卖方",
        to_club_name="买方",
        transfer_type="permanent",
        status="completed",
        transfer_date=when,
        season="2026/27",
        currency=None,
        base_fee=None,
        effective_fee=None,
        source="fm27_transfer_man",
        source_id=None,
        confidence=0.9,
        verification_status="VERIFIED",
        learning_eligible=True,
    )
    payload.update(overrides)
    return Transfer(**payload)  # type: ignore[arg-type]


def test_per_window_batches_and_statuses(db: Session, save: FmSave) -> None:
    db.add_all(
        [
            _transfer(save.id, "summer-ok", date(2026, 7, 15)),
            _transfer(
                save.id, "summer-pending", date(2026, 7, 20), status="pending", learning_eligible=False
            ),
            _transfer(
                save.id, "summer-type", date(2026, 7, 25), transfer_type="staff", learning_eligible=False
            ),
            _transfer(save.id, "winter-ok", date(2027, 1, 10)),
        ]
    )
    db.flush()
    windows = transfer_windows.ensure_windows(
        db,
        save.id,
        date(2027, 8, 24),
        country="England",
        include_open=False,
        trusted_game_date=True,
    )
    selection = transfer_windows.select_historical_windows(
        save.id, date(2027, 8, 24), country="England"
    )
    state = market_initialization.record_passive_window_state(
        db,
        save.id,
        windows,
        game_date=date(2027, 8, 24),
        selection=selection,
    )
    assert state["selection"]["status"] == transfer_windows.SELECTION_SELECTED
    assert len(state["batches"]) == 2
    summer = next(row for row in state["batches"] if row["window_type"] == "SUMMER")
    winter = next(row for row in state["batches"] if row["window_type"] == "WINTER")
    assert summer["season_id"] == "2026/27"
    assert summer["window_name"] == "夏窗"
    assert summer["discovered"] == 3
    assert summer["learning_eligible"] == 1
    assert summer["excluded"] == {
        "total": 2,
        "reasons": {
            "not_completed": 1,
            "registration_without_terms": 0,
            "not_verified": 0,
            "type_not_learning_eligible": 1,
        },
    }
    assert summer["batch_id"] == f"{save.id}:2026/27:SUMMER"
    assert summer["learning_version"]
    assert winter["season_id"] == "2026/27"
    assert winter["discovered"] == 1 and winter["learning_eligible"] == 1
    assert state["status"] == market_initialization.INIT_PARTIAL


def test_date_unverified_and_rule_unknown_batches(db: Session, save: FmSave) -> None:
    windows = transfer_windows.ensure_windows(
        db, save.id, None, include_open=False, trusted_game_date=True
    )
    unverified = market_initialization.record_passive_window_state(
        db, save.id, windows, game_date=None, source="test"
    )
    assert unverified["status"] == market_initialization.INIT_DATE_UNVERIFIED
    assert all(row["status"] == transfer_windows.DATE_UNVERIFIED for row in unverified["batches"])

    unknown_windows = transfer_windows.ensure_windows(
        db,
        save.id,
        date(2026, 10, 1),
        country="Atlantis",
        include_open=False,
        trusted_game_date=True,
    )
    unknown = market_initialization.record_passive_window_state(
        db,
        save.id,
        unknown_windows,
        game_date=date(2026, 10, 1),
        source="test",
        selection=transfer_windows.select_historical_windows(
            1, date(2026, 10, 1), country="Atlantis"
        ),
    )
    assert unknown["status"] == market_initialization.INIT_WINDOW_RULE_UNKNOWN
    assert all(
        row["status"] == transfer_windows.WINDOW_RULE_UNKNOWN for row in unknown["batches"]
    )


def test_save_isolation_and_repeat_initialization(db: Session, save: FmSave) -> None:
    other = FmSave(
        user_id=save.user_id,
        name="动态窗口隔离存档",
        game_version="27.1.1",
        game_build="27.1.1+2511875",
        is_active=False,
    )
    db.add(other)
    db.flush()
    db.add(_transfer(save.id, "save-a", date(2026, 7, 15)))
    db.add(_transfer(other.id, "save-b", date(2026, 7, 16)))
    db.flush()

    for target in (save, other):
        windows = transfer_windows.ensure_windows(
            db,
            target.id,
            date(2026, 10, 1),
            country="England",
            include_open=False,
            trusted_game_date=True,
        )
        state = market_initialization.record_passive_window_state(
            db, target.id, windows, game_date=date(2026, 10, 1), source="test"
        )
        assert state["save_id"] == target.id
        assert sum(row["discovered"] for row in state["batches"]) == 1
        assert {row["batch_id"].split(":")[0] for row in state["batches"]} == {str(target.id)}

    first = market_initialization.initialization_state(db, save.id)
    second = market_initialization.initialization_state(db, other.id)
    assert first["save_id"] == save.id and second["save_id"] == other.id
    assert first["status"] == market_initialization.INIT_PARTIAL
    assert second["status"] == market_initialization.INIT_PARTIAL
