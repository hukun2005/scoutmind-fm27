"""V4.3.2 Phase 3：跨赛季市场知识的年份标注与回退。"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select

from app.models import FmSave, Player, PlayerInstance, Transfer
from app.services.market_knowledge import MIN_SAMPLE, market_baseline
from tests.helpers import club_row, import_document, player_row, scan_document


def _seed(db, save: FmSave) -> PlayerInstance:
    import_document(
        db,
        scan_document(
            scan_id=f"v432-mk-{save.id}",
            clubs=[club_row("C1", "Northbridge United", user_club=True)],
            players=[player_row("P1", "Zhang Wei", ca=150, pa=170, position="ST", age=22)],
        ),
    )
    db.commit()
    return db.scalar(
        select(PlayerInstance)
        .join(Player, Player.id == PlayerInstance.player_id)
        .where(PlayerInstance.fm_save_id == save.id)
    )


def _transfer(db, save: FmSave, instance: PlayerInstance, index: int, season: str) -> None:
    db.add(
        Transfer(
            fm_save_id=save.id,
            source_record_id=f"mk-{save.id}-{season}-{index}",
            player_instance_id=instance.id,
            player_name="Zhang Wei",
            transfer_date=date(2025, 8, 1),
            season=season,
            transfer_type="permanent",
            status="completed",
            currency="EUR",
            base_fee=1_000_000 + index * 100_000,
            fee_paid=1_000_000 + index * 100_000,
            effective_fee=float(1_000_000 + index * 100_000),
            player_age_at_transfer=22,
            player_ca_at_transfer=150,
            source="test",
        )
    )


def test_historical_market_is_labelled_not_current_season(client, db, save: FmSave) -> None:
    instance = _seed(db, save)
    for index in range(MIN_SAMPLE):
        _transfer(db, save, instance, index, "2025/26")
    db.commit()

    baseline = market_baseline(db, save.id, {"season": "2026/27", "position_group": "FW", "age_band": "21-24"})

    assert baseline["baseline_source"] == "same_save_history"
    assert baseline["is_current_season"] is False
    assert baseline["historical_reference"] is True
    assert baseline["knowledge_scope"] == "historical"
    assert baseline["season_label"] == "2026/27"
    assert baseline["sample_size"] >= MIN_SAMPLE
    assert baseline["median"] is not None
    assert baseline["p25"] is not None and baseline["p75"] is not None
    assert baseline["not_a_quote"] is True
    assert "2025/26" in baseline["seasons"]


def test_current_season_samples_are_marked_current(client, db, save: FmSave) -> None:
    instance = _seed(db, save)
    for index in range(MIN_SAMPLE):
        _transfer(db, save, instance, index, "2026/27")
    db.commit()

    baseline = market_baseline(db, save.id, {"season": "2026/27", "position_group": "FW"})

    assert baseline["baseline_source"] == "current_season"
    assert baseline["is_current_season"] is True
    assert baseline["historical_reference"] is False
    assert baseline["sample_sufficient"] is True


def test_empty_market_returns_none_not_zero(client, db, save: FmSave) -> None:
    _seed(db, save)

    baseline = market_baseline(db, save.id, {"season": "2026/27"})

    assert baseline["sample_size"] == 0
    assert baseline["median"] is None
    assert baseline["confidence"] == "none"
    assert baseline["not_a_quote"] is True


def test_market_knowledge_endpoint(client, db, save: FmSave) -> None:
    instance = _seed(db, save)
    for index in range(MIN_SAMPLE):
        _transfer(db, save, instance, index, "2025/26")
    db.commit()

    response = client.get("/api/v1/market/knowledge?season=2026/27&position_group=FW")

    assert response.status_code == 200
    payload = response.json()
    assert payload["historical_reference"] is True
    assert payload["season_label"] == "2026/27"
    assert payload["not_a_quote"] is True
