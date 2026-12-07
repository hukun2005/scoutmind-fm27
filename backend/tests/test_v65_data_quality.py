"""V6.5 data-quality closure: denominators, field states, snapshot idempotency."""

from __future__ import annotations

from datetime import date, datetime, timezone

from app.analytics.development import growth_profile
from app.models import FmSave, Player, PlayerInstance, PlayerSnapshot, Transfer
from app.services.data_quality import (
    STATUS_INVALID,
    STATUS_MISSING,
    STATUS_NOT_READ,
    STATUS_PARTIAL,
    field_quality_report,
)

from tests.helpers import club_row, import_document, player_row, scan_document, season_stats


def _report(db, save):
    return field_quality_report(db, save.id)


def _fields(report):
    return {
        field["key"]: field
        for layer in report["layers"]
        for field in layer["fields"]
    }


def test_denominators_split_snapshot_and_transfer_only_players(client, db, save: FmSave) -> None:
    import_document(
        db,
        scan_document(
            scan_id="v65-denominator",
            clubs=[club_row("C1", "Northbridge United", user_club=True)],
            players=[player_row("P1", "Snapshot Player")],
        ),
    )
    stub_player = Player(full_name="Transfer Only", normalized_name="transfer only")
    db.add(stub_player)
    db.flush()
    stub = PlayerInstance(
        player_id=stub_player.id,
        fm_save_id=save.id,
        save_local_uid="STUB-1",
    )
    db.add(stub)
    db.flush()
    db.add(
        Transfer(
            fm_save_id=save.id,
            source_record_id="T-STUB-1",
            player_instance_id=stub.id,
            player_name="Transfer Only",
            transfer_type="permanent",
            status="completed",
            transfer_date=date(2026, 7, 1),
            currency="UNKNOWN",
            source="fmsuperscout",
        )
    )
    db.commit()

    report = _report(db, save)
    assert report["denominators"]["player_instances"] == 2
    assert report["denominators"]["players_with_snapshot"] == 1
    assert report["denominators"]["players_without_snapshot"] == 1
    assert report["denominators"]["transfer_only_players"] == 1

    summary = client.get(f"/api/v1/saves/{save.id}/summary").json()
    coverage = summary["coverage"]
    assert coverage["players"] == 2
    assert coverage["players_with_snapshot"] == 1
    assert coverage["transfer_only_players"] == 1


def test_missing_and_invalid_fields_are_not_zero(client, db, save: FmSave) -> None:
    import_document(
        db,
        scan_document(
            scan_id="v65-missing",
            clubs=[club_row("C1", "Northbridge United", user_club=True)],
            players=[
                player_row(
                    "P1",
                    "Impossible Player",
                    ca=170,
                    pa=160,
                    value=None,
                    contract_end=None,
                    club_uid=None,
                )
            ],
        ),
    )
    fields = _fields(_report(db, save))

    ca_pa = fields["ca_pa"]
    assert ca_pa["status"] == STATUS_INVALID
    assert ca_pa["format_valid"] == 0
    assert ca_pa["source_confirmed"] == 0
    assert ca_pa["ai_eligible"] == 0

    for key in ("market_value", "contract_end", "club_link"):
        assert fields[key]["status"] == STATUS_MISSING
        assert fields[key]["available"] == 0
        assert fields[key]["coverage_rate"] == 0.0
        assert fields[key]["ai_eligible"] == 0


def test_match_stats_are_not_read_not_zero(client, db, save: FmSave) -> None:
    import_document(
        db,
        scan_document(
            scan_id="v65-stats",
            clubs=[club_row("C1", "Northbridge United", user_club=True)],
            players=[player_row("P1", "No Stats Player")],
        ),
    )
    fields = _fields(_report(db, save))
    for key in ("appearances", "minutes", "goals_assists", "cards_rating"):
        assert fields[key]["status"] == STATUS_NOT_READ
        assert fields[key]["available"] == 0
        assert "0" in fields[key]["reason"] and "不得用 0" in fields[key]["reason"]


def test_uid_reuse_is_a_conflict_group(client, db, save: FmSave) -> None:
    import_document(
        db,
        scan_document(
            scan_id="v65-uid-1",
            clubs=[club_row("C1", "Northbridge United", user_club=True)],
            players=[player_row("P1", "Old Player", age=25)],
        ),
    )
    import_document(
        db,
        scan_document(
            scan_id="v65-uid-2",
            clubs=[club_row("C1", "Northbridge United", user_club=True)],
            players=[player_row("P1", "New Player", age=18)],
        ),
    )
    report = _report(db, save)
    assert report["uid"]["duplicate_uid_groups"] == 1
    assert report["uid"]["conflicting_uid_groups"] == 1
    assert _fields(report)["uid"]["status"] == STATUS_PARTIAL


def test_same_game_date_rescans_are_one_observation_point(db, save: FmSave) -> None:
    first = scan_document(
        scan_id="v65-day-1",
        when=datetime(2026, 11, 1, 8, tzinfo=timezone.utc),
        clubs=[club_row("C1", "Northbridge United", user_club=True)],
        players=[player_row("P1", "Same Day", ca=140)],
    )
    second = scan_document(
        scan_id="v65-day-2",
        when=datetime(2026, 11, 1, 20, tzinfo=timezone.utc),
        clubs=[club_row("C1", "Northbridge United", user_club=True)],
        players=[player_row("P1", "Same Day", ca=140)],
    )
    import_document(db, first)
    outcome = import_document(db, second)

    # 原始快照 append-only：重复扫描保留两条，但只有一个 game_date 观测点。
    assert outcome.snapshots_created == 1
    assert db.query(PlayerSnapshot).count() == 2
    report = _report(db, save)
    assert report["denominators"]["distinct_game_dates"] == 1
    assert report["denominators"]["players_with_two_dates"] == 0


def test_same_game_date_with_changed_content_keeps_both_raw_rows(db, save: FmSave) -> None:
    first = scan_document(
        scan_id="v65-change-1",
        when=datetime(2026, 11, 1, 8, tzinfo=timezone.utc),
        clubs=[club_row("C1", "Northbridge United", user_club=True)],
        players=[player_row("P1", "Changed", ca=140)],
    )
    second = scan_document(
        scan_id="v65-change-2",
        when=datetime(2026, 11, 1, 20, tzinfo=timezone.utc),
        clubs=[club_row("C1", "Northbridge United", user_club=True)],
        players=[player_row("P1", "Changed", ca=155)],
    )
    import_document(db, first)
    outcome = import_document(db, second)

    assert outcome.snapshots_created == 1
    snapshots = db.query(PlayerSnapshot).all()
    assert len(snapshots) == 2
    assert {snapshot.game_date for snapshot in snapshots} == {date(2026, 11, 1)}
    # Same game date is still one observation point; no false growth timeline.
    report = _report(db, save)
    assert report["denominators"]["players_with_two_dates"] == 0


def test_growth_profile_sorts_by_game_date_and_folds_same_day(db, save: FmSave) -> None:
    first = scan_document(
        scan_id="v65-growth-1",
        when=datetime(2026, 11, 1, 8, tzinfo=timezone.utc),
        clubs=[club_row("C1", "Northbridge United", user_club=True)],
        players=[player_row("P1", "Growth Sort", ca=100)],
    )
    first["scan"]["game_date"] = "2027-01-01"
    second = scan_document(
        scan_id="v65-growth-2",
        when=datetime(2027, 2, 1, 8, tzinfo=timezone.utc),
        clubs=[club_row("C1", "Northbridge United", user_club=True)],
        players=[player_row("P1", "Growth Sort", ca=110)],
    )
    second["scan"]["game_date"] = "2026-12-01"
    import_document(db, first)
    import_document(db, second)
    # 同一天再扫一次，仍应只有一个观测点。
    third = scan_document(
        scan_id="v65-growth-3",
        when=datetime(2027, 2, 2, 8, tzinfo=timezone.utc),
        clubs=[club_row("C1", "Northbridge United", user_club=True)],
        players=[player_row("P1", "Growth Sort", ca=115)],
    )
    third["scan"]["game_date"] = "2026-12-01"
    import_document(db, third)

    instance = db.query(PlayerInstance).filter(PlayerInstance.fm_save_id == save.id).one()
    report = growth_profile(db, instance.id)
    assert [point["date"] for point in report["points"]] == ["2026-12-01", "2027-01-01"]
    assert report["rates"]["overall_per_month"] is not None
    assert all(interval["months"] is None or interval["months"] >= 0 for interval in report["rates"]["intervals"])


def test_nonempty_statistics_block_is_counted_in_import_coverage(db, save: FmSave) -> None:
    document = scan_document(
        scan_id="v65-stats-coverage",
        clubs=[club_row("C1", "Northbridge United", user_club=True)],
        players=[player_row("P1", "With Stats", statistics=[season_stats()])],
    )
    outcome = import_document(db, document)

    assert outcome.coverage["statistics"] == 1.0
    assert outcome.statistics_created == 1
