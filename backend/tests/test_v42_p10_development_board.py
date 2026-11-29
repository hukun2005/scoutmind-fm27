"""V4.2 P10: the bulk development board keeps the per-player growth semantics."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from app.analytics.development import development_board, growth_profile
from app.ingestion.importer import ScanImporter
from app.ingestion.protocol import ScanPayload
from app.models import Player, PlayerInstance
from app.quality.dedup import build_canonicals

from tests.helpers import player_row, scan_document


def _import(db, save, scan_id: str, when: datetime, players: list[dict]) -> None:
    payload = scan_document(scan_id=scan_id, when=when, players=players)
    ScanImporter(db).import_payload(save.id, ScanPayload.model_validate(payload))
    db.commit()


def _instance_id(db, save, name: str) -> int:
    return db.scalar(
        select(PlayerInstance.id)
        .join(Player, Player.id == PlayerInstance.player_id)
        .where(PlayerInstance.fm_save_id == save.id, Player.full_name == name)
    )


def test_bulk_board_matches_single_player_profile(db, save) -> None:
    _import(
        db,
        save,
        "p10-a",
        datetime(2026, 7, 1, 9, tzinfo=timezone.utc),
        [
            player_row("A", "Young Grower", ca=100, age=20),
            player_row("B", "Old Grower", ca=100, age=30),
        ],
    )
    _import(
        db,
        save,
        "p10-b",
        datetime(2026, 7, 2, 9, tzinfo=timezone.utc),
        [
            player_row("A", "Young Grower", ca=104, age=20),
            player_row("B", "Old Grower", ca=105, age=30),
            player_row("C", "Single Scan", ca=90, age=20),
        ],
    )
    build_canonicals(db, save.id, dry_run=False)

    board = development_board(db, save.id, limit=10, min_age=23)
    assert board["total"] == 1
    item = board["items"][0]
    assert item["player"]["name"] == "Young Grower"

    profile = growth_profile(db, _instance_id(db, save, "Young Grower"))
    assert item["overall_per_month"] == profile["rates"]["overall_per_month"]
    assert item["classification"] == profile["rates"]["classification"]
    assert item["outlook"] == profile["outlook"]
    assert item["advice_top"] == (profile["advice"] or [{}])[0]
    # The board must not run the per-player position query; detail requests still return positions.
    assert item["player"]["positions"] == {}


def test_board_age_filter_and_min_snapshots(db, save) -> None:
    _import(db, save, "p10-c", datetime(2026, 7, 1, 9, tzinfo=timezone.utc), [player_row("A", "Young", ca=100, age=20)])
    _import(db, save, "p10-d", datetime(2026, 7, 2, 9, tzinfo=timezone.utc), [player_row("A", "Young", ca=102, age=20)])
    build_canonicals(db, save.id, dry_run=False)

    assert development_board(db, save.id, limit=10, min_age=19)["total"] == 0
    assert development_board(db, save.id, limit=10, min_age=23)["total"] == 1
    assert development_board(db, save.id, limit=10, min_age=None)["total"] == 1
