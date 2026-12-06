from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ClubTransferAmountMonth, FmSave, PlayerSeasonClub
from app.services import historical_transfer_sources as hs


def _finance_row(**overrides: object) -> SimpleNamespace:
    values = dict(
        club_uid="618",
        club_name="Brighton",
        month=date(2026, 7, 1),
        net_transfers=12_883_162,
        balance=77_275_238,
        income_excluding_transfers=7_586_578,
        expenditure_excluding_transfers=1_000_000,
        total_income=7_588_894,
        total_expenditure=5_000_000,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def _season_row(**overrides: object) -> SimpleNamespace:
    values = dict(
        player_uid="2000000001",
        player_name="Test Player",
        club_uid="618",
        club_name="Brighton",
        season_year=2026,
        rated_appearances=30,
        starts=28,
        goals=10,
        assists=5,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def _fake_save(finance_rows=None, season_rows=None) -> SimpleNamespace:
    return SimpleNamespace(
        finances=lambda: iter(finance_rows or []),
        player_season_history=lambda: iter(season_rows or []),
    )


def test_collect_finance_months_marks_aggregate_and_currency() -> None:
    rows = [_finance_row(), _finance_row(club_uid="619", club_name="Everton", net_transfers=None)]
    records = hs.collect_finance_months(_fake_save(finance_rows=rows), currency="GBP")
    assert len(records) == 2
    assert records[0].net_transfers == 12_883_162
    assert records[0].currency == "GBP"
    assert records[0].granularity == "AGGREGATE"
    assert records[0].verification_status == "PARTIALLY_VERIFIED"
    assert records[0].source == "fmsave_finance_month"
    assert records[0].source_record_id.startswith("fm-")
    # 未知金额保留 None，绝不写 0
    assert records[1].net_transfers is None


def test_collect_finance_months_dedupes() -> None:
    rows = [_finance_row(), _finance_row()]
    records = hs.collect_finance_months(_fake_save(finance_rows=rows), currency="GBP")
    assert len(records) == 1


def test_collect_player_season_history_parses_club() -> None:
    rows = [_season_row(), _season_row(player_uid="2000000002", club_uid="619", season_year=2025)]
    records = hs.collect_player_season_history(_fake_save(season_rows=rows))
    assert len(records) == 2
    assert records[0].player_uid == "2000000001"
    assert records[0].club_uid == "618"
    assert records[0].season_year == 2026
    assert records[0].source == "fmsave_player_season_history"
    assert records[0].source_record_id.startswith("sh-")


def test_source_record_ids_are_deterministic() -> None:
    a = hs.collect_finance_months(_fake_save(finance_rows=[_finance_row()]), currency="GBP")[0]
    b = hs.collect_finance_months(_fake_save(finance_rows=[_finance_row()]), currency="GBP")[0]
    assert a.source_record_id == b.source_record_id


def test_finance_import_idempotent_and_save_isolated(
    db: Session, save: FmSave, monkeypatch
) -> None:
    record = hs.ClubFinanceMonthRecord(
        club_uid="618",
        club_name="Brighton",
        month=date(2026, 7, 1),
        net_transfers=12_883_162,
        balance=77_275_238,
        income_excluding_transfers=7_586_578,
        expenditure_excluding_transfers=1_000_000,
        total_income=7_588_894,
        total_expenditure=5_000_000,
        currency="GBP",
        granularity="AGGREGATE",
        source=hs.SOURCE_FINANCE_MONTH,
        source_record_id="fm-deadbeef",
        raw_payload_hash="hash",
        raw_payload_json="{}",
        verification_status="PARTIALLY_VERIFIED",
    )
    monkeypatch.setattr(
        hs, "read_finance_months", lambda *_args, **_kwargs: [record]
    )
    first = hs.import_club_finance_history(
        db, fm_save_id=save.id, save_path="unused.fm", currency="GBP",
        game_date=date(2026, 8, 17),
    )
    db.commit()
    assert first == {"created": 1, "existing": 0}
    row = db.scalar(
        select(ClubTransferAmountMonth).where(ClubTransferAmountMonth.fm_save_id == save.id)
    )
    assert row is not None
    assert row.net_transfers == 12_883_162
    assert row.currency == "GBP"
    assert row.granularity == "AGGREGATE"

    again = hs.import_club_finance_history(
        db, fm_save_id=save.id, save_path="unused.fm", currency="GBP",
        game_date=date(2026, 8, 17),
    )
    assert again == {"created": 0, "existing": 1}

    # 另一个存档 id 应当独立导入
    other = FmSave(user_id=save.user_id, name="另一存档", game_version="27.0", game_build="test")
    db.add(other)
    db.commit()
    other_result = hs.import_club_finance_history(
        db, fm_save_id=other.id, save_path="unused.fm", currency="GBP",
        game_date=date(2026, 8, 17),
    )
    assert other_result == {"created": 1, "existing": 0}


def test_season_import_idempotent(db: Session, save: FmSave, monkeypatch) -> None:
    record = hs.PlayerSeasonClubRecord(
        player_uid="2000000001",
        player_name="Test Player",
        club_uid="618",
        club_name="Brighton",
        season_year=2026,
        source=hs.SOURCE_SEASON_HISTORY,
        source_record_id="sh-deadbeef",
        raw_payload_hash="hash",
        raw_payload_json="{}",
        verification_status="PARTIALLY_VERIFIED",
    )
    monkeypatch.setattr(
        hs, "read_player_season_history", lambda *_args, **_kwargs: [record]
    )
    first = hs.import_player_season_history(
        db, fm_save_id=save.id, save_path="unused.fm", game_date=date(2026, 8, 17)
    )
    db.commit()
    assert first == {"created": 1, "existing": 0}
    row = db.scalar(
        select(PlayerSeasonClub).where(PlayerSeasonClub.fm_save_id == save.id)
    )
    assert row is not None
    assert row.player_uid == "2000000001"
    assert row.club_uid == "618"
    assert row.season_year == 2026

    again = hs.import_player_season_history(
        db, fm_save_id=save.id, save_path="unused.fm", game_date=date(2026, 8, 17)
    )
    assert again == {"created": 0, "existing": 1}
