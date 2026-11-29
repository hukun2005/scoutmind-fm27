"""V4.2.2：历史快照链路审计与成长分析空状态诊断。"""

from __future__ import annotations

from datetime import date, datetime, timezone

from app.analytics.development import development_board
from app.analytics.history_pipeline import audit, diagnose_empty
from app.ingestion.importer import ScanImporter
from app.ingestion.protocol import ScanPayload

from tests.helpers import player_row, scan_document


def _scan(
    db, save_id: int, name: str, uid: str, game_date: date, observed: datetime, ca: int = 140
) -> None:
    doc = scan_document(
        scan_id=f"pipe-{save_id}-{uid}-{game_date}-{ca}",
        when=observed,
        players=[player_row(uid, name, ca=ca, pa=170)],
    )
    doc["scan"]["game_date"] = game_date.isoformat()
    ScanImporter(db).import_payload(save_id, ScanPayload.model_validate(doc))
    db.commit()


def test_no_snapshots_reports_no_snapshots(db, save) -> None:
    data = audit(db, save.id)
    assert data["layers"]["raw_snapshots"] == 0
    assert data["layers"]["players_eligible_for_growth"] == 0
    diagnosis = diagnose_empty(db, save.id)
    assert diagnosis["code"] == "no_snapshots"


def test_single_game_date_is_reported_as_root_cause(db, save) -> None:
    same_day = date(2026, 7, 14)
    _scan(db, save.id, "SAME", "U-SAME", same_day, datetime(2026, 11, 19, 10, tzinfo=timezone.utc), ca=140)
    _scan(db, save.id, "SAME", "U-SAME", same_day, datetime(2026, 11, 20, 10, tzinfo=timezone.utc), ca=142)

    data = audit(db, save.id)
    layers = data["layers"]
    assert layers["raw_snapshots"] == 2
    assert layers["distinct_game_dates"] == 1
    assert layers["distinct_real_world_observation_days"] == 2
    assert layers["instances_with_two_or_more_rights"] == 1
    assert layers["instances_with_two_or_more_game_dates"] == 0
    assert layers["players_eligible_for_growth"] == 0
    assert data["excluded"]["single_game_date_only"] == 1

    diagnosis = diagnose_empty(db, save.id)
    assert diagnosis["code"] == "single_game_date"
    assert "2026-07-14" in diagnosis["message"]

    # 榜单为空时必须带上原因，而不是只返回 total=0。
    board = development_board(db, save.id, limit=20, min_age=23)
    assert board["total"] == 0
    assert board["empty_reason"]["code"] == "single_game_date"
    assert board["pipeline"]["distinct_game_dates"] == 1


def test_two_game_dates_enable_growth(db, save) -> None:
    _scan(db, save.id, "GROW", "U-GROW", date(2026, 7, 14), datetime(2026, 11, 19, 10, tzinfo=timezone.utc), ca=140)
    _scan(db, save.id, "GROW", "U-GROW", date(2026, 9, 14), datetime(2026, 11, 20, 10, tzinfo=timezone.utc), ca=145)

    data = audit(db, save.id)
    assert data["layers"]["distinct_game_dates"] == 2
    assert data["layers"]["instances_with_two_or_more_game_dates"] == 1
    assert data["layers"]["players_eligible_for_growth"] >= 1

    board = development_board(db, save.id, limit=20, min_age=23)
    assert board["total"] == 1
    assert board["items"][0]["player"]["name"] == "GROW"
    assert "empty_reason" not in board


def test_observed_at_days_do_not_count_as_game_dates(db, save) -> None:
    """现实采集跨两天但游戏日期相同，必须仍然只算一个观测点。"""
    same_day = date(2026, 7, 14)
    for day, ca in ((18, 140), (19, 141), (20, 142), (21, 143)):
        _scan(
            db,
            save.id,
            "FLAT",
            "U-FLAT",
            same_day,
            datetime(2026, 11, day, 10, tzinfo=timezone.utc),
            ca=ca,
        )
    data = audit(db, save.id)
    assert data["layers"]["raw_snapshots"] == 4
    assert data["layers"]["distinct_real_world_observation_days"] == 4
    assert data["layers"]["distinct_game_dates"] == 1
    assert data["layers"]["players_eligible_for_growth"] == 0
