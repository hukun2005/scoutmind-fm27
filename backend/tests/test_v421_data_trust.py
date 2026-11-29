"""V4.2.1 P3: the global data-trust summary must stay honest and save-scoped."""

from __future__ import annotations

from datetime import datetime, timezone

from app.analytics.trust import data_trust_summary
from app.ingestion.importer import ScanImporter
from app.ingestion.protocol import ScanPayload
from app.models import FmSave

from tests.helpers import player_row, scan_document


def _import(db, save, players: list[dict], source: str = "fm27_live_reader") -> None:
    payload = scan_document(
        scan_id=f"trust-{save.id}-{len(players)}",
        when=datetime(2026, 7, 1, 9, tzinfo=timezone.utc),
        players=players,
        source=source,
    )
    ScanImporter(db).import_payload(save.id, ScanPayload.model_validate(payload))
    db.commit()


def _metrics(summary: dict) -> dict[str, dict]:
    return {item["key"]: item for item in summary["metrics"]}


def test_empty_save_reports_unavailable(db, save) -> None:
    summary = data_trust_summary(db, save.id)
    assert summary["players"] == 0
    assert summary["is_demo"] is False
    assert summary["metrics"][0]["state"] == "unavailable"
    assert summary["notes"]


def test_missing_fields_are_missing_not_zero(db, save) -> None:
    _import(
        db,
        save,
        [player_row("A", "No Market", ca=120, pa=150, value=None, contract_end=None, club_uid=None)],
    )
    summary = data_trust_summary(db, save.id)
    metrics = _metrics(summary)
    assert metrics["ca_pa"]["state"] == "verified"
    assert metrics["market_value"]["state"] == "missing"
    assert metrics["contract"]["state"] == "missing"
    assert metrics["club_link"]["state"] == "missing"
    assert metrics["history"]["state"] == "insufficient"
    assert metrics["growth"]["state"] == "insufficient"
    assert metrics["transfers"]["state"] == "missing"
    assert metrics["statistics"]["state"] == "missing"
    assert any("只有一个观测日期" in note for note in summary["notes"])


def test_save_isolation_never_mixes_counts(db, save) -> None:
    _import(db, save, [player_row("A", "Owned", ca=120, pa=150)])
    other = FmSave(user_id=save.user_id, name="另一个存档", game_version="27.0", game_build="test", is_active=False)
    db.add(other)
    db.commit()

    own = data_trust_summary(db, save.id)
    other_summary = data_trust_summary(db, other.id)
    assert own["players"] == 1
    assert other_summary["players"] == 0
    assert other_summary["metrics"][0]["state"] == "unavailable"


def test_integrity_anomaly_is_flagged(db, save) -> None:
    _import(db, save, [player_row("A", "Impossible", ca=170, pa=150)])
    metrics = _metrics(data_trust_summary(db, save.id))
    assert metrics["integrity"]["state"] == "anomaly"
    assert metrics["integrity"]["available"] == 0


def test_synthetic_source_is_labelled_demo(db, save) -> None:
    _import(db, save, [player_row("A", "Fixture Player", ca=120, pa=150)], source="synthetic_fixture")
    summary = data_trust_summary(db, save.id)
    assert summary["is_demo"] is True
    assert any("演示数据" in note for note in summary["notes"])
