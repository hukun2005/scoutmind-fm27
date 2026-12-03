"""V4.5.7 发布收口回归：全局货币同步与逐层转会审计。

所有用例只使用临时数据库与临时偏好目录，不读取、不修改真实 FM27 存档。
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.models import (
    FmSave,
    SaveCurrencyProfile,
    Transfer,
    TransferLearningEvent,
    User,
)
from app.services import ledger_coverage
from app.services.currency import calibration, engine, fm_preferences, monitor
from app.services.transfer_ledger.coverage import SelectedLeagueTransferCoverageAuditor
from app.services.transfer_ledger.extractor import ExtractionResult, LedgerRecord


def _write_pref(directory: Path, selected: int, last_saved: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "selected_currency.xml").write_text(
        f'<record><integer id="value" value="{selected}"/></record>',
        encoding="utf-8",
    )
    (directory / "currency.xml").write_text(
        '<record><integer id="value" value="0"/></record>', encoding="utf-8"
    )
    (directory / "last_saved_game.xml").write_text(
        f'<record><string id="value">{last_saved}</string></record>', encoding="utf-8"
    )


def _user(db: Session) -> User:
    user = db.query(User).filter(User.username == "local").one_or_none()
    if user is None:
        user = User(username="local", display_name="本地用户")
        db.add(user)
        db.flush()
    return user


def _save(db: Session, name: str) -> FmSave:
    row = FmSave(
        user_id=_user(db).id,
        name=name,
        game_version="FM27",
        game_build=calibration.CALIBRATED_BUILD,
        is_active=True,
    )
    db.add(row)
    db.commit()
    return row


def test_in_game_switch_syncs_global_display_currency(
    db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """7→0→7：游戏内切换货币必须同步全局显示币种，且不覆盖原始金额。"""
    _write_pref(tmp_path, 7, "C:/games/demo.fm")
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    mon = monitor.CurrencyPreferenceMonitor()
    mon.poll()
    save = _save(db, "demo")

    first = mon.apply_to_save(db, save)
    db.commit()
    assert first["applied"] is True
    assert first["currency"] == "EUR"
    # 默认显示币种本来就是 EUR，无需改写。
    pref = engine.get_display_preference(db, save.user_id)
    assert pref.display_currency == "EUR"

    _write_pref(tmp_path, 0, "C:/games/demo.fm")
    assert mon.poll()["changed"] is True
    second = mon.apply_to_save(db, save)
    db.commit()
    assert second["currency"] == "GBP"
    assert second["display_sync"]["applied"] is True
    pref = engine.get_display_preference(db, save.user_id)
    assert pref.display_currency == "GBP"
    assert pref.source == "save_detection"

    _write_pref(tmp_path, 7, "C:/games/demo.fm")
    mon.poll()
    third = mon.apply_to_save(db, save)
    db.commit()
    assert third["display_sync"]["applied"] is True
    assert engine.get_display_preference(db, save.user_id).display_currency == "EUR"


def test_independent_display_choice_is_not_overridden(
    db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V4.5.7：只有用户明确选择“独立显示”模式时，自动同步才不覆盖。"""
    _write_pref(tmp_path, 0, "C:/games/demo.fm")
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    mon = monitor.CurrencyPreferenceMonitor()
    mon.poll()
    save = _save(db, "demo")
    engine.set_display_preference(
        db,
        save.user_id,
        display_currency="USD",
        mode=engine.CURRENCY_MODE_INDEPENDENT,
    )
    db.commit()

    applied = mon.apply_to_save(db, save)
    db.commit()
    assert applied["applied"] is True
    assert applied["display_sync"]["status"] == engine.CURRENCY_STATUS_USER_OVERRIDE
    assert applied["display_sync"]["applied"] is False
    pref = engine.get_display_preference(db, save.user_id)
    assert pref.display_currency == "USD"
    assert pref.mode == engine.CURRENCY_MODE_INDEPENDENT


def test_currency_preference_is_isolated_between_saves(
    db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_pref(tmp_path, 0, "C:/games/beta.fm")
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    mon = monitor.CurrencyPreferenceMonitor()
    mon.poll()
    alpha = _save(db, "alpha")
    beta = _save(db, "beta")

    rejected = mon.apply_to_save(db, alpha)
    applied = mon.apply_to_save(db, beta)
    db.commit()
    assert rejected["applied"] is False
    assert "另一个存档" in rejected["reason"]
    assert applied["applied"] is True
    assert applied["currency"] == "GBP"
    alpha_profile = db.query(SaveCurrencyProfile).filter(
        SaveCurrencyProfile.fm_save_id == alpha.id
    ).one_or_none()
    beta_profile = db.query(SaveCurrencyProfile).filter(
        SaveCurrencyProfile.fm_save_id == beta.id
    ).one()
    assert alpha_profile is None
    assert beta_profile.currency == "GBP"


def _record(**overrides) -> LedgerRecord:
    base = dict(
        source_record_id="tm-1",
        ordinal=1,
        player_uid="1001",
        player_name="Player One",
        player_age=24,
        buyer_team_id=11,
        buyer_club_uid="111",
        buyer_club_name="Buyer FC",
        buyer_nation_id=1,
        seller_team_id=22,
        seller_club_uid="222",
        seller_club_name="Seller FC",
        seller_nation_id=1,
        record_kind=2,
        raw_status_code=20,
        transfer_type="PERMANENT",
        transaction_status="completed",
        verification="VERIFIED",
        verification_reasons=[],
        fee_raw=1_000_000,
        transfer_date=date(2026, 7, 1),
        submitted_on=date(2026, 6, 28),
        terms_status="NOT_STORED",
    )
    base.update(overrides)
    return LedgerRecord(**base)


def test_coverage_layers_explain_unstored_rows() -> None:
    records = [
        _record(source_record_id="k1"),
        _record(source_record_id="k1"),  # 同一来源 ID：必须计入重复
        _record(source_record_id="k2", player_uid=None),
        _record(source_record_id="k3", buyer_club_uid=None),
    ]
    result = ExtractionResult(
        build=calibration.CALIBRATED_BUILD,
        game_date=date(2027, 8, 24),
        schema=36,
        gate_state="OPEN",
        gate_reason=None,
        rows_total=100,
        parsed_rows=60,
        empty_slots=10,
        kind_counts={1: 10, 2: 40, 3: 10},
        status_counts={20: 12},
        records=records,
        skipped_by_status={15: 20, 19: 3, 99: 2},
        clause_state_counts={},
        non_transfer_rows=10,
        unreadable_transfer_rows=2,
        duplicate_source_ids=1,
        missing_player_uid=1,
        missing_buyer_uid=1,
        missing_seller_uid=0,
        learning_eligible_records=1,
    )
    body = SelectedLeagueTransferCoverageAuditor().audit(result)
    layers = body["layers"]
    assert layers["save_declared_rows"] == 100
    assert layers["rows_boundary_parsed"] == 60
    assert layers["empty_slots"] == 10
    assert layers["rows_not_walked"] == 30
    assert layers["non_transfer_rows"] == 10
    assert layers["unreadable_transfer_rows"] == 2
    assert layers["status_cancelled"] == 20
    assert layers["status_rejected"] == 0
    assert layers["status_unrecognized"] == 2
    assert layers["duplicate_source_ids"] == 1
    assert layers["missing_player_uid"] == 1
    assert layers["missing_buyer_uid"] == 1
    assert layers["learning_eligible_records"] == 1


def test_ledger_audit_reports_learning_events(db: Session, save: FmSave) -> None:
    db.add(
        Transfer(
            fm_save_id=save.id,
            source_record_id="r-1",
            player_name="Player One",
            player_uid="p-1",
            from_club_name="Seller",
            from_club_uid="c-1",
            to_club_name="Buyer",
            to_club_uid="c-2",
            transfer_type="permanent",
            status="completed",
            transfer_date=date(2027, 7, 1),
            source="fm27_transfer_man",
            verification_status="VERIFIED",
            terms_status="NOT_STORED",
        )
    )
    db.add_all(
        [
            TransferLearningEvent(
                fm_save_id=save.id,
                event_key="e1",
                event_type="TRANSFER_COMPLETED",
                verification_status="CONFIRMED",
                learning_eligible=True,
                source="fm27_transfer_man",
            ),
            TransferLearningEvent(
                fm_save_id=save.id,
                event_key="e2",
                event_type="LISTING_CHANGED",
                verification_status="PARTIAL",
                learning_eligible=False,
                source="fm27_transfer_man",
            ),
        ]
    )
    db.commit()

    body = ledger_coverage.audit_ledger(db, save.id)
    assert body["learning"]["events_total"] == 2
    assert body["learning"]["learning_eligible"] == 1
    assert body["source_layers"] is None
