"""V4.5.4 货币引擎单元测试。

覆盖：EUR→USD、USD→CNY、GBP→EUR、历史汇率、未知币种、汇率缺失、小数精度、
原始金额不变、条款换算与过期提示。金额断言全部使用 Decimal 精确比较。
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.models import FmSave, Transfer
from app.services.currency import engine
from app.services.currency.constants import (
    BASE_CURRENCY,
    CONVERSION_CONVERTED,
    CONVERSION_RATE_UNAVAILABLE,
    CONVERSION_SAME_CURRENCY,
    CONVERSION_UNKNOWN_CURRENCY,
    RATE_SOURCE_MANUAL,
    STALE_AFTER_DAYS,
)

RATES = {"EUR": "1", "USD": "1.0835", "GBP": "0.85", "CNY": "7.8", "JPY": "170"}


def _seed(db: Session, effective: date, rates: dict[str, str] | None = None) -> None:
    engine.upsert_snapshot(
        db,
        rates=rates or RATES,
        source=RATE_SOURCE_MANUAL,
        effective_date=effective,
        is_manual=True,
    )
    db.commit()


def test_eur_to_usd_uses_decimal(db: Session) -> None:
    _seed(db, date(2026, 6, 1))
    result = engine.convert("50000000", "EUR", "USD", db=db, on_date=date(2026, 6, 2))
    assert result.status == CONVERSION_CONVERTED
    assert result.converted_amount == Decimal("54175000.00")
    assert result.rate == Decimal("1.0835")
    assert result.original_currency == "EUR"


def test_usd_to_cny_cross_rate(db: Session) -> None:
    _seed(db, date(2026, 6, 1))
    result = engine.convert("1000", "USD", "CNY", db=db, on_date=date(2026, 6, 1))
    assert result.status == CONVERSION_CONVERTED
    expected = (Decimal("1000") * Decimal("7.8") / Decimal("1.0835")).quantize(Decimal("0.01"))
    assert result.converted_amount == expected


def test_gbp_to_eur(db: Session) -> None:
    _seed(db, date(2026, 6, 1))
    result = engine.convert("85", "GBP", "EUR", db=db, on_date=date(2026, 6, 1))
    assert result.status == CONVERSION_CONVERTED
    assert result.converted_amount == Decimal("100.00")


def test_same_currency_never_touches_rates(db: Session) -> None:
    result = engine.convert("123.45", "GBP", "GBP", db=db, on_date=date(2026, 1, 1))
    assert result.status == CONVERSION_SAME_CURRENCY
    assert result.converted_amount == Decimal("123.45")
    assert result.rate == Decimal("1")


def test_historical_rate_is_not_today_rate(db: Session) -> None:
    _seed(db, date(2026, 1, 1), {"EUR": "1", "USD": "1.10"})
    _seed(db, date(2026, 6, 1), {"EUR": "1", "USD": "1.20"})
    early = engine.convert("100", "EUR", "USD", db=db, on_date=date(2026, 3, 1))
    late = engine.convert("100", "EUR", "USD", db=db, on_date=date(2026, 6, 2))
    assert early.converted_amount == Decimal("110.00")
    assert early.rate_date == date(2026, 1, 1)
    assert late.converted_amount == Decimal("120.00")
    assert late.rate_date == date(2026, 6, 1)


def test_no_history_before_first_snapshot_means_unconverted(db: Session) -> None:
    _seed(db, date(2026, 6, 1))
    result = engine.convert("100", "EUR", "USD", db=db, on_date=date(2025, 12, 1))
    assert result.status == CONVERSION_RATE_UNAVAILABLE
    assert result.converted_amount is None
    assert result.original_amount == Decimal("100")


def test_unknown_currency_is_never_assumed(db: Session) -> None:
    _seed(db, date(2026, 6, 1))
    result = engine.convert("100", None, "USD", db=db, on_date=date(2026, 6, 1))
    assert result.status == CONVERSION_UNKNOWN_CURRENCY
    assert result.converted_amount is None
    missing = engine.convert("100", "ZZZ", "USD", db=db, on_date=date(2026, 6, 1))
    assert missing.status == CONVERSION_UNKNOWN_CURRENCY


def test_missing_target_rate_keeps_original(db: Session) -> None:
    _seed(db, date(2026, 6, 1), {"EUR": "1", "USD": "1.1"})
    result = engine.convert("100", "EUR", "PLN", db=db, on_date=date(2026, 6, 1))
    assert result.status == CONVERSION_RATE_UNAVAILABLE
    assert result.converted_amount is None
    assert "PLN" in (result.message or "")


def test_decimal_precision_without_float_drift(db: Session) -> None:
    _seed(db, date(2026, 6, 1), {"EUR": "1", "USD": "1.2345678901"})
    result = engine.convert("333333.33", "EUR", "USD", db=db, on_date=date(2026, 6, 1))
    expected = (Decimal("333333.33") * Decimal("1.2345678901")).quantize(Decimal("0.01"))
    assert result.converted_amount == expected
    assert result.rate == Decimal("1.2345678901")


def test_stale_rate_is_flagged_but_usable(db: Session) -> None:
    old = date(2026, 1, 1)
    _seed(db, old)
    result = engine.convert(
        "100", "EUR", "USD", db=db, on_date=old + timedelta(days=STALE_AFTER_DAYS + 1)
    )
    assert result.status == CONVERSION_CONVERTED
    assert result.stale is True
    assert result.converted_amount == Decimal("108.35")


def test_original_amount_never_mutated(save: FmSave, db: Session) -> None:
    _seed(db, date(2026, 6, 1))
    row = Transfer(
        fm_save_id=save.id,
        source_record_id="t-1",
        player_name="Original Player",
        transfer_type="permanent",
        status="completed",
        transfer_date=date(2026, 6, 1),
        currency="EUR",
        base_fee=50_000_000.0,
        source="fm27_live_reader",
    )
    db.add(row)
    db.commit()
    engine.convert(row.base_fee, row.currency, "USD", db=db, on_date=row.transfer_date)
    db.refresh(row)
    assert row.currency == "EUR"
    assert row.base_fee == 50_000_000.0


def test_clause_normalization_records_traceability(save: FmSave, db: Session) -> None:
    _seed(db, date(2026, 6, 1))
    record = engine.record_normalization(
        db,
        save_id=save.id,
        scope_type="clause",
        scope_id=99,
        amount="2000000",
        currency="EUR",
        target_currency="USD",
        on_date=date(2026, 6, 1),
        trust="IMPORTED",
        evidence={"clause_type": "APPEARANCE_BONUS"},
    )
    db.commit()
    payload = engine.conversion_payload(record)
    assert Decimal(payload["converted_amount"]) == Decimal("2167000.00")
    assert Decimal(payload["original_amount"]) == Decimal("2000000.00")
    assert payload["rate_source"] == RATE_SOURCE_MANUAL
    assert payload["status"] == CONVERSION_CONVERTED


def test_display_preference_validation(db: Session, save: FmSave) -> None:
    user_id = save.user_id
    row = engine.set_display_preference(db, user_id, display_currency="usd")
    assert row.display_currency == "USD"
    with pytest.raises(ValueError):
        engine.set_display_preference(db, user_id, display_currency="XXX")
    assert engine.get_display_preference(db, user_id).display_currency == "USD"
    assert BASE_CURRENCY == "EUR"
