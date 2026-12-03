"""V4.5.5 数据情报审计、存档币种声明与金额归一化测试。"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CurrencyConversion, FmSave, Transfer
from app.services import transfer_integrity
from app.services.currency import detection, providers
from app.services.passive_transfer import runtime as sync_runtime


def _transfer(db: Session, save: FmSave, *, record_id: str, currency: str = "UNKNOWN", fee: float = 1000.0) -> Transfer:
    row = Transfer(
        fm_save_id=save.id,
        source_record_id=record_id,
        player_name=f"Player {record_id}",
        transfer_type="PERMANENT",
        status="completed",
        transfer_date=date(2026, 11, 30),
        currency=currency,
        base_fee=fee,
        source="passive_sync",
        verification_status="VERIFIED",
        learning_eligible=True,
    )
    db.add(row)
    db.commit()
    return row


def test_unknown_currency_is_not_converted(db: Session, save: FmSave) -> None:
    _transfer(db, save, record_id="tm-unknown")
    providers.save_manual_rates(db, {"EUR": "1", "USD": "1.25"}, effective_date=date(2026, 11, 29))

    result = transfer_integrity.normalize_save_amounts(db, save.id)
    db.commit()

    assert result["records"] == 0
    assert result["unresolved_currency"] >= 1
    assert result["save_currency"]["currency"] is None
    rows = db.scalars(
        select(CurrencyConversion).where(CurrencyConversion.fm_save_id == save.id)
    ).all()
    assert rows == []


def test_declared_currency_enables_traceable_conversion(db: Session, save: FmSave) -> None:
    _transfer(db, save, record_id="tm-declared")
    providers.save_manual_rates(
        db, {"EUR": "1", "GBP": "0.8"}, effective_date=date(2026, 11, 29)
    )
    detection.declare_save_currency(db, save.id, "GBP", note="测试声明")
    db.commit()

    result = transfer_integrity.normalize_save_amounts(db, save.id)
    db.commit()

    assert result["records"] == 1
    assert result["converted"] == 1
    assert result["currency_sources"].get("save_profile:user_declared") == 1
    row = db.scalar(
        select(CurrencyConversion).where(
            CurrencyConversion.fm_save_id == save.id,
            CurrencyConversion.scope_type == "transfer.base_fee",
        )
    )
    assert row is not None
    assert row.original_currency == "GBP"
    assert Decimal(str(row.converted_amount)) == Decimal("1250")
    assert row.rate_date == date(2026, 11, 29)
    assert row.trust == "PARTIALLY_VERIFIED"


def test_detection_does_not_overwrite_user_declaration(db: Session, save: FmSave) -> None:
    _transfer(db, save, record_id="tm-keep-declared")
    detection.declare_save_currency(db, save.id, "EUR")
    db.commit()

    result = detection.detect_save_currency(db, save.id)
    db.commit()

    assert result["currency"] == "EUR"
    assert result["status"] == "CONFIRMED"
    assert detection.resolved_currency(db, save.id)["currency"] == "EUR"


def test_declare_rejects_unsupported_currency(client: TestClient) -> None:
    response = client.post(
        "/api/v1/currency/save-currency/declare", json={"currency": "XXX"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_currency"


def test_intelligence_audit_reports_real_blocks(client: TestClient, db: Session, save: FmSave) -> None:
    _transfer(db, save, record_id="tm-audit")
    response = client.get("/api/v1/intelligence/audit")
    assert response.status_code == 200
    body = response.json()
    assert body["version"] == "v4.5.5"
    assert body["save"]["save_id"] == save.id
    assert body["transfers"]["total"] >= 1
    assert body["transfers"]["completed"] >= 1
    assert "clauses" in body and "items" in body["clauses"]
    assert body["learning"]["trust_separated"] is True
    assert body["rules"]["real_data_only"] is True
    keys = {item["key"] for item in body["limitations"]}
    assert "save_currency_unknown" in keys


def test_runtime_single_flight_returns_busy(db: Session) -> None:
    rt = sync_runtime.BackgroundSyncRuntime()
    assert rt._tick_lock.acquire(blocking=False) is True
    try:
        result = rt._run_tick()
    finally:
        rt._tick_lock.release()
    assert result["phase"] == "BUSY"
    assert result["next_interval_seconds"] == rt.config.min_interval_seconds


def test_runtime_stop_invalidates_old_thread_generation(db: Session) -> None:
    """停止后再启动，旧线程代次必须失效，不能在后台继续 tick。"""
    rt = sync_runtime.BackgroundSyncRuntime()
    old_event = rt._stop
    rt._generation = 3
    rt.stop()
    assert rt._generation == 4
    assert old_event.is_set() is True
    # 旧线程即使还在等待，也只会退出，不会进入下一次 tick。
    assert rt._generation != 3
