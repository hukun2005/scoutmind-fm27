"""V4.2.1 P1: SQL pre-filtering, page-only materialisation and cache invalidation.

The board must keep the exact semantics of ``growth_profile`` while doing bounded work on large
saves. These tests cover the canonical path, the legacy (no canonical rows) fallback, pagination
and cache invalidation; they never assert performance numbers that depend on the machine.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import select

from app.analytics.development import development_board, growth_profile
from app.ingestion.importer import ScanImporter
from app.ingestion.protocol import ScanPayload
from app.models import Player, PlayerInstance, PlayerObservationCanonical, PlayerObservationCanonicalAction
from app.quality.dedup import build_canonicals
from app.services import query_cache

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


def test_canonical_path_matches_single_profile_and_pages(db, save) -> None:
    """Canonical rows present: the board ranks in SQL but reports the same growth as the detail."""
    _import(
        db,
        save,
        "v421-a",
        datetime(2026, 7, 1, 9, tzinfo=timezone.utc),
        [
            player_row("A", "Fast Grower", ca=100, age=20),
            player_row("B", "Slow Grower", ca=100, age=20),
            player_row("C", "Flat Player", ca=100, age=20),
        ],
    )
    _import(
        db,
        save,
        "v421-b",
        datetime(2026, 8, 1, 9, tzinfo=timezone.utc),
        [
            player_row("A", "Fast Grower", ca=108, age=20),
            player_row("B", "Slow Grower", ca=102, age=20),
            player_row("C", "Flat Player", ca=100, age=20),
        ],
    )
    build_canonicals(db, save.id, dry_run=False)

    board = development_board(db, save.id, limit=2, min_age=23)
    assert board["total"] == 3
    assert len(board["items"]) == 2
    names = [item["player"]["name"] for item in board["items"]]
    assert names == ["Fast Grower", "Slow Grower"]

    for item in board["items"]:
        profile = growth_profile(db, _instance_id(db, save, item["player"]["name"]))
        assert item["overall_per_month"] == profile["rates"]["overall_per_month"]
        assert item["recent_per_month"] == profile["rates"]["recent_per_month"]
        assert item["classification"] == profile["rates"]["classification"]
        assert item["outlook"] == profile["outlook"]
        assert item["advice_top"] == (profile["advice"] or [{}])[0]


def test_legacy_players_without_canonical_rows_still_appear(db, save) -> None:
    """No canonical rows yet: the board falls back to raw snapshots, exactly as before."""
    _import(db, save, "v421-c", datetime(2026, 7, 1, 9, tzinfo=timezone.utc), [player_row("A", "Legacy Grower", ca=100, age=20)])
    _import(db, save, "v421-d", datetime(2026, 7, 2, 9, tzinfo=timezone.utc), [player_row("A", "Legacy Grower", ca=104, age=20)])

    board = development_board(db, save.id, limit=10, min_age=23)
    assert board["total"] == 1
    profile = growth_profile(db, _instance_id(db, save, "Legacy Grower"))
    assert board["items"][0]["overall_per_month"] == profile["rates"]["overall_per_month"]


def test_age_filter_uses_latest_raw_snapshot(db, save) -> None:
    _import(db, save, "v421-e", datetime(2026, 7, 1, 9, tzinfo=timezone.utc), [player_row("A", "Young", ca=100, age=20)])
    _import(db, save, "v421-f", datetime(2026, 7, 2, 9, tzinfo=timezone.utc), [player_row("A", "Young", ca=102, age=20)])
    build_canonicals(db, save.id, dry_run=False)

    assert development_board(db, save.id, limit=10, min_age=19)["total"] == 0
    assert development_board(db, save.id, limit=10, min_age=23)["total"] == 1
    assert development_board(db, save.id, limit=10, min_age=None)["total"] == 1


def test_cache_is_invalidated_by_new_snapshot(db, save) -> None:
    _import(db, save, "v421-g", datetime(2026, 7, 1, 9, tzinfo=timezone.utc), [player_row("A", "Cached", ca=100, age=20)])
    _import(db, save, "v421-h", datetime(2026, 8, 1, 9, tzinfo=timezone.utc), [player_row("A", "Cached", ca=104, age=20)])
    build_canonicals(db, save.id, dry_run=False)

    first = development_board(db, save.id, limit=10, min_age=23)
    assert first["items"][0]["overall_per_month"] == 4.0

    # A new observation changes the data revision, so the cached board must not be reused.
    _import(db, save, "v421-i", datetime(2026, 9, 1, 9, tzinfo=timezone.utc), [player_row("A", "Cached", ca=112, age=20)])
    build_canonicals(db, save.id, dry_run=False)

    second = development_board(db, save.id, limit=10, min_age=23)
    assert second["items"][0]["overall_per_month"] == 6.0
    assert second["items"][0]["ca_delta"] == 12


def test_canonical_review_action_changes_data_revision(db, save) -> None:
    """Manual review only updates canonical status; the append-only action must bust the cache."""
    _import(db, save, "v421-j", datetime(2026, 7, 1, 9, tzinfo=timezone.utc), [player_row("A", "Reviewed", ca=100, age=20)])
    build_canonicals(db, save.id, dry_run=False)
    before = query_cache.data_revision(db, save.id)

    db.add(
        PlayerObservationCanonicalAction(
            canonical_id=db.scalar(
                select(PlayerObservationCanonical.id).where(
                    PlayerObservationCanonical.fm_save_id == save.id,
                    PlayerObservationCanonical.player_instance_id == _instance_id(db, save, "Reviewed"),
                )
            ),
            fm_save_id=save.id,
            player_instance_id=_instance_id(db, save, "Reviewed"),
            game_date=date(2026, 7, 1),
            reviewer_user_id=save.user_id,
            action="keep_pending",
            previous_status="needs_review",
            new_status="needs_review",
            reason="test",
        )
    )
    db.commit()
    assert query_cache.data_revision(db, save.id) != before


def test_large_page_is_bounded_but_total_is_complete(db, save) -> None:
    """600 players: the response only materialises the requested page, total stays complete."""
    first = [player_row(f"P{index}", f"Player {index}", ca=100, age=20) for index in range(600)]
    second = [player_row(f"P{index}", f"Player {index}", ca=100 + (index % 5), age=20) for index in range(600)]
    _import(db, save, "v421-big-1", datetime(2026, 7, 1, 9, tzinfo=timezone.utc), first)
    _import(db, save, "v421-big-2", datetime(2026, 8, 1, 9, tzinfo=timezone.utc), second)
    build_canonicals(db, save.id, dry_run=False)

    page = development_board(db, save.id, limit=25, min_age=23)
    assert page["total"] == 600
    assert len(page["items"]) == 25
    nxt = development_board(db, save.id, limit=25, min_age=23)
    assert [item["player"]["name"] for item in nxt["items"]] == [item["player"]["name"] for item in page["items"]]
