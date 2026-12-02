"""V4.5.4 货币 API 集成测试（SQLite + FastAPI TestClient）。"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import FmSave, Transfer
from app.services.currency import providers


def _transfer(db: Session, save: FmSave, *, record_id: str, currency: str, fee: float = 10_000_000) -> None:
    db.add(
        Transfer(
            fm_save_id=save.id,
            source_record_id=record_id,
            player_name=f"Player {record_id}",
            transfer_type="permanent",
            status="completed",
            transfer_date=date(2026, 6, 1),
            currency=currency,
            currency_original=currency,
            base_fee=fee,
            source="fm27_live_reader",
        )
    )
    db.commit()


def test_config_seeds_offline_rates(client: TestClient) -> None:
    response = client.get("/api/v1/currency/config")
    assert response.status_code == 200
    body = response.json()
    assert body["base_currency"] == "EUR"
    assert body["preference"]["display_currency"] == "EUR"
    assert any(item["code"] == "CNY" for item in body["supported"])
    assert body["rates"]["available"] is True
    assert body["rules"]["original_amount_immutable"] is True


def test_preference_roundtrip(client: TestClient) -> None:
    updated = client.put("/api/v1/currency/preference", json={"display_currency": "USD"})
    assert updated.status_code == 200
    assert updated.json()["display_currency"] == "USD"
    fetched = client.get("/api/v1/currency/preference").json()
    assert fetched["display_currency"] == "USD"

    invalid = client.put("/api/v1/currency/preference", json={"display_currency": "XXX"})
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "invalid_currency"


def test_convert_endpoint_uses_date(client: TestClient, db: Session) -> None:
    providers.save_manual_rates(db, {"EUR": "1", "USD": "1.10"}, effective_date=date(2026, 1, 1))
    providers.save_manual_rates(db, {"EUR": "1", "USD": "1.30"}, effective_date=date(2026, 7, 1))
    response = client.get(
        "/api/v1/currency/convert",
        params={
            "amount": "100",
            "from_currency": "EUR",
            "to_currency": "USD",
            "on_date": "2026-03-01",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert Decimal(body["converted_amount"]) == Decimal("110.00")
    assert body["rate_date"] == "2026-01-01"


def test_convert_unknown_currency_never_returns_number(client: TestClient) -> None:
    response = client.get(
        "/api/v1/currency/convert",
        params={"amount": "100", "from_currency": "ZZZ", "to_currency": "USD"},
    )
    assert response.status_code == 200
    assert response.json()["converted_amount"] is None
    assert response.json()["status"] == "UNKNOWN_CURRENCY"


def test_refresh_success_and_failure_keeps_cache(client: TestClient, monkeypatch) -> None:
    def fake_fetch(_url: str) -> bytes:
        return (
            b'{"result":"success","time_last_update_utc":"Mon, 01 Jun 2026 00:00:01 +0000",'
            b'"rates":{"EUR":1,"USD":1.22,"CNY":8.1,"GBP":0.84}}'
        )

    original = providers.fetch_latest_rates
    monkeypatch.setattr(providers, "fetch_latest_rates", lambda fetch=None: original(fake_fetch))
    ok = client.post("/api/v1/currency/rates/refresh")
    assert ok.status_code == 200
    assert ok.json()["effective_date"] == "2026-06-01"

    def failing(fetch=None):
        raise providers.RateProviderError("模拟断网")

    monkeypatch.setattr(providers, "fetch_latest_rates", failing)
    failed = client.post("/api/v1/currency/rates/refresh")
    assert failed.status_code == 502
    assert failed.json()["error"]["code"] == "rate_provider_unavailable"
    assert failed.json()["error"]["details"]["cached"]["available"] is True


def test_manual_rates_validation(client: TestClient) -> None:
    bad = client.post("/api/v1/currency/rates/manual", json={"rates": {"USD": -1}})
    assert bad.status_code == 422
    good = client.post("/api/v1/currency/rates/manual", json={"rates": {"USD": "1.2", "CNY": "8.4"}})
    assert good.status_code == 200
    assert good.json()["source"] == "manual"


def test_save_currency_detection_confirmed(client: TestClient, db: Session, save: FmSave) -> None:
    _transfer(db, save, record_id="a1", currency="GBP")
    _transfer(db, save, record_id="a2", currency="GBP")
    body = client.post("/api/v1/currency/save-currency/detect").json()
    assert body["currency"] == "GBP"
    assert body["status"] in {"CONFIRMED", "DETECTED"}
    assert body["cross_currency_allowed"] is True
    assert body["evidence"]["sources"]


def test_save_currency_conflict_blocks_cross_currency(client: TestClient, db: Session, save: FmSave) -> None:
    _transfer(db, save, record_id="b1", currency="EUR")
    _transfer(db, save, record_id="b2", currency="GBP")
    body = client.post("/api/v1/currency/save-currency/detect").json()
    assert body["currency"] is None
    assert body["status"] == "CONFLICT"
    assert body["cross_currency_allowed"] is False


def test_save_currency_unknown_without_data(client: TestClient, db: Session, save: FmSave) -> None:
    body = client.get("/api/v1/currency/save-currency").json()
    assert body["status"] == "UNKNOWN"
    assert body["currency"] is None


def test_coverage_endpoint(client: TestClient, db: Session, save: FmSave) -> None:
    _transfer(db, save, record_id="c1", currency="EUR")
    body = client.get("/api/v1/currency/coverage").json()
    assert body["transfers"] == 1
    assert body["transfers_with_amount"] == 1
    assert "转会费" in body["fields"]
