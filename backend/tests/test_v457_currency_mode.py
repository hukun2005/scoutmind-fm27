"""V4.5.7 P1：FM27 货币跟随/独立双模式回归测试（15 项）。

只使用临时偏好目录与测试数据库，不读取、不修改真实 FM27 存档。
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FmSave, Transfer, User
from app.services.currency import calibration, engine, fm_preferences, monitor


def _write_pref(directory: Path, selected: int, last_saved: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "selected_currency.xml").write_text(
        f'<record>\n  <integer id="value" value="{selected}"/>\n</record>\n',
        encoding="utf-8",
    )
    (directory / "currency.xml").write_text(
        '<record>\n  <integer id="value" value="0"/>\n</record>\n', encoding="utf-8"
    )
    (directory / "negative_currency_format.xml").write_text(
        '<record>\n  <integer id="value" value="0"/>\n</record>\n', encoding="utf-8"
    )
    (directory / "last_saved_game.xml").write_text(
        f'<record>\n  <string id="value">{last_saved}</string>\n</record>\n',
        encoding="utf-8",
    )


def _new_save(db: Session, name: str, build: str = calibration.CALIBRATED_BUILD) -> FmSave:
    user = db.scalar(select(User).where(User.username == "local"))
    if user is None:
        user = User(username="local", display_name="本地用户")
        db.add(user)
        db.flush()
    row = FmSave(user_id=user.id, name=name, game_version="FM27", game_build=build, is_active=True)
    db.add(row)
    db.commit()
    return row


@pytest.fixture()
def save(db: Session) -> FmSave:
    """本文件统一使用与真实校准构建一致的存档，避免误触发 BUILD_MISMATCH。"""
    return _new_save(db, "测试存档", calibration.CALIBRATED_BUILD)


def test_default_mode_follows_fm27(db: Session, save: FmSave) -> None:
    row = engine.get_display_preference(db, save.user_id)
    assert row.mode == engine.CURRENCY_MODE_FOLLOW
    assert row.source == "default"


def test_default_currency_auto_detected(
    db: Session, save: FmSave, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_pref(tmp_path, 7, f"C:/saves/{save.name}.fm")
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    mon = monitor.CurrencyPreferenceMonitor()
    mon.poll()

    result = mon.apply_to_save(db, save)
    db.commit()
    assert result["applied"] is True
    assert result["currency_status"] == engine.CURRENCY_STATUS_FM27_DETECTED
    assert engine.get_display_preference(db, save.user_id).display_currency == "EUR"


def test_in_game_eur_to_gbp_syncs_display(
    db: Session, save: FmSave, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_pref(tmp_path, 7, f"C:/saves/{save.name}.fm")
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    mon = monitor.CurrencyPreferenceMonitor()
    mon.poll()
    mon.apply_to_save(db, save)
    db.commit()

    _write_pref(tmp_path, 0, f"C:/saves/{save.name}.fm")
    mon.poll()
    result = mon.apply_to_save(db, save)
    db.commit()
    assert result["currency_status"] == engine.CURRENCY_STATUS_FM27_DETECTED
    assert engine.get_display_preference(db, save.user_id).display_currency == "GBP"


def test_in_game_gbp_to_eur_syncs_display(
    db: Session, save: FmSave, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_pref(tmp_path, 0, f"C:/saves/{save.name}.fm")
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    mon = monitor.CurrencyPreferenceMonitor()
    mon.poll()
    mon.apply_to_save(db, save)
    db.commit()
    assert engine.get_display_preference(db, save.user_id).display_currency == "GBP"

    _write_pref(tmp_path, 7, f"C:/saves/{save.name}.fm")
    mon.poll()
    mon.apply_to_save(db, save)
    db.commit()
    assert engine.get_display_preference(db, save.user_id).display_currency == "EUR"


def test_independent_mode_is_not_overridden(
    db: Session, save: FmSave, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine.set_display_preference(
        db, save.user_id, display_currency="USD", mode=engine.CURRENCY_MODE_INDEPENDENT
    )
    db.commit()
    _write_pref(tmp_path, 0, f"C:/saves/{save.name}.fm")
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    mon = monitor.CurrencyPreferenceMonitor()
    mon.poll()

    result = mon.apply_to_save(db, save)
    db.commit()
    sync = result["display_sync"]
    assert sync["status"] == engine.CURRENCY_STATUS_USER_OVERRIDE
    assert engine.get_display_preference(db, save.user_id).display_currency == "USD"


def test_exit_independent_rereads_game_currency(
    db: Session, save: FmSave, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine.set_display_preference(
        db, save.user_id, display_currency="USD", mode=engine.CURRENCY_MODE_INDEPENDENT
    )
    db.commit()
    _write_pref(tmp_path, 0, f"C:/saves/{save.name}.fm")
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))

    engine.set_currency_mode(db, save.user_id, engine.CURRENCY_MODE_FOLLOW)
    snapshot = fm_preferences.read_currency_preference(
        game_build=save.game_build, db=db
    )
    assert snapshot.detected_iso == "GBP"
    engine.sync_display_currency_from_save(db, user_id=save.user_id, currency=snapshot.detected_iso)
    db.commit()
    assert engine.get_display_preference(db, save.user_id).display_currency == "GBP"


def test_unknown_index_is_unresolved(
    db: Session, save: FmSave, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_pref(tmp_path, 8, f"C:/saves/{save.name}.fm")
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    mon = monitor.CurrencyPreferenceMonitor()
    mon.poll()

    result = mon.apply_to_save(db, save)
    assert result["applied"] is False
    assert result["currency_status"] == engine.CURRENCY_STATUS_UNRESOLVED
    assert engine.get_display_preference(db, save.user_id).display_currency == "EUR"


def test_build_mismatch_does_not_apply(
    db: Session, save: FmSave, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_pref(tmp_path, 7, f"C:/saves/{save.name}.fm")
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    mismatch_save = _new_save(db, save.name, "28.0.0+999")
    mon = monitor.CurrencyPreferenceMonitor()
    mon.poll()

    result = mon.apply_to_save(db, mismatch_save)
    assert result["applied"] is False
    assert result["currency_status"] == engine.CURRENCY_STATUS_BUILD_MISMATCH


def test_corrupted_preference_keeps_last_valid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_pref(tmp_path, 7, "C:/saves/test.fm")
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    mon = monitor.CurrencyPreferenceMonitor()
    mon.poll()

    (tmp_path / "selected_currency.xml").write_text("<broken", encoding="utf-8")
    (tmp_path / "currency.xml").unlink()
    after = mon.poll()
    assert after["available"] is False
    assert after["kept_previous"] is True
    assert mon.snapshot()["last_valid"]["selected_currency_index"] == 7


def test_temporarily_unreadable_preference_keeps_last_valid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_pref(tmp_path, 7, "C:/saves/test.fm")
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    mon = monitor.CurrencyPreferenceMonitor()
    mon.poll()

    monkeypatch.setattr(fm_preferences, "_read_int", lambda path: None)
    after = mon.poll()
    assert after["available"] is False
    assert mon.snapshot()["last_valid"]["selected_currency_index"] == 7


def test_game_closed_and_reopened(
    db: Session, save: FmSave, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", "Z:/definitely/missing")
    mon = monitor.CurrencyPreferenceMonitor()
    assert mon.poll()["available"] is False  # 游戏未运行

    _write_pref(tmp_path, 0, f"C:/saves/{save.name}.fm")
    reopened = mon.poll()
    assert reopened["changed"] is True
    applied = mon.apply_to_save(db, save)
    db.commit()
    assert applied["applied"] is True
    assert engine.get_display_preference(db, save.user_id).display_currency == "GBP"


def test_multi_save_switch_isolated(
    db: Session, save: FmSave, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = _new_save(db, "另一个存档")
    _write_pref(tmp_path, 7, f"C:/saves/{save.name}.fm")
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    mon = monitor.CurrencyPreferenceMonitor()
    mon.poll()

    applied = mon.apply_to_save(db, save)
    assert applied["applied"] is True
    rejected = mon.apply_to_save(db, other)
    assert rejected["applied"] is False

    _write_pref(tmp_path, 0, f"C:/saves/{other.name}.fm")
    mon.poll()
    now_other = mon.apply_to_save(db, other)
    db.commit()
    assert now_other["applied"] is True
    assert now_other["currency"] == "GBP"


def test_app_restart_restores_persisted_preference(
    db: Session, save: FmSave, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_pref(tmp_path, 0, f"C:/saves/{save.name}.fm")
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    mon = monitor.CurrencyPreferenceMonitor()
    mon.poll()
    mon.apply_to_save(db, save)
    db.commit()

    # 模拟应用重启：清掉缓存后重新读取数据库。
    db.expire_all()
    restored = engine.get_display_preference(db, save.user_id)
    assert restored.display_currency == "GBP"
    assert restored.mode == engine.CURRENCY_MODE_FOLLOW


def test_currency_switch_during_background_sync(
    db: Session, save: FmSave, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_pref(tmp_path, 7, f"C:/saves/{save.name}.fm")
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    mon = monitor.CurrencyPreferenceMonitor()
    mon.poll()
    mon.apply_to_save(db, save)

    # 后台同步进行中，用户在游戏内切到 GBP。
    _write_pref(tmp_path, 0, f"C:/saves/{save.name}.fm")
    during = mon.poll()
    assert during["changed"] is True
    applied = mon.apply_to_save(db, save)
    db.commit()
    assert applied["currency_status"] == engine.CURRENCY_STATUS_FM27_DETECTED
    assert engine.get_display_preference(db, save.user_id).display_currency == "GBP"


def test_original_transfer_amount_unchanged(db: Session, save: FmSave) -> None:
    transfer = Transfer(
        fm_save_id=save.id,
        source_record_id="rec-1",
        player_name="测试球员",
        transfer_type="PERMANENT",
        status="completed",
        transfer_date=date(2027, 1, 1),
        currency="EUR",
        base_fee=10_000_000.0,
        effective_fee=10_000_000.0,
        source="test",
    )
    db.add(transfer)
    db.commit()

    engine.sync_display_currency_from_save(db, user_id=save.user_id, currency="GBP")
    db.commit()
    db.expire_all()
    stored = db.scalar(select(Transfer).where(Transfer.source_record_id == "rec-1"))
    assert stored is not None
    assert stored.base_fee == 10_000_000.0
    assert stored.effective_fee == 10_000_000.0
    assert stored.currency == "EUR"


def test_follow_mode_overrides_legacy_user_source(
    db: Session, save: FmSave
) -> None:
    """历史遗留的 source=user 不得永久阻止默认跟随模式。"""
    row = engine.get_display_preference(db, save.user_id)
    row.source = "user"
    row.display_currency = "USD"
    row.mode = engine.CURRENCY_MODE_FOLLOW
    db.commit()

    result = engine.sync_display_currency_from_save(db, user_id=save.user_id, currency="GBP")
    db.commit()
    assert result["applied"] is True
    assert result["status"] == engine.CURRENCY_STATUS_FM27_DETECTED
    assert engine.get_display_preference(db, save.user_id).display_currency == "GBP"


def test_fm27_preferences_uses_active_save_build(
    client, save: FmSave, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """设置页不再传构建号：后端自动从活动存档取构建并给出统一状态。"""
    _write_pref(tmp_path, 7, f"C:/saves/{save.name}.fm")
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))

    response = client.get("/api/v1/currency/fm27-preferences")
    assert response.status_code == 200
    payload = response.json()
    assert payload["game_build"] == calibration.CALIBRATED_BUILD
    assert payload["build_source"] == "active_save"
    assert payload["detected_iso"] == "EUR"
    assert payload["currency_status"] == engine.CURRENCY_STATUS_FM27_DETECTED


def test_switch_mode_api_rereads_game_currency(
    client, save: FmSave, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_pref(tmp_path, 0, f"C:/saves/{save.name}.fm")
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))

    independent = client.put("/api/v1/currency/preference", json={"mode": "independent"})
    assert independent.status_code == 200
    assert independent.json()["mode"] == "independent"

    followed = client.put("/api/v1/currency/preference", json={"mode": "follow_fm27"})
    assert followed.status_code == 200
    assert followed.json()["mode"] == "follow_fm27"
    assert followed.json()["display_currency"] == "GBP"
    assert followed.json()["currency_status"] == engine.CURRENCY_STATUS_FM27_DETECTED
