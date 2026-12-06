"""V4.5.6 货币索引校准与偏好变化监测测试。

只使用临时目录中的偏好文件与测试数据库；不读取、不修改真实游戏存档。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CurrencyRateSnapshot, FmSave, SaveCurrencyProfile
from app.services.currency import calibration, engine, fm_preferences, monitor


def _write_pref(directory: Path, selected: int, last_saved: str = "C:/saves/test.fm") -> None:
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
        f'<record>\n  <string id="value">{last_saved}</string>\n</record>\n', encoding="utf-8"
    )


def test_builtin_calibration_requires_matching_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_pref(tmp_path, selected=7)
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))

    matching = fm_preferences.read_currency_preference(
        game_build=calibration.CALIBRATED_BUILD
    )
    assert matching.mapping_status == fm_preferences.MAPPING_VERIFIED
    assert matching.detected_iso == "EUR"
    assert matching.mapping_resolution["status"] == "VERIFIED"

    unknown_build = fm_preferences.read_currency_preference(game_build=None)
    assert unknown_build.detected_iso is None
    assert unknown_build.mapping_status == fm_preferences.MAPPING_UNRESOLVED
    assert unknown_build.mapping_resolution["status"] == "BUILD_UNKNOWN"

    other_build = fm_preferences.read_currency_preference(game_build="28.0.0+1")
    assert other_build.detected_iso is None
    assert other_build.mapping_resolution["status"] == "BUILD_MISMATCH"


def test_fm27_1_1_save_does_not_inherit_27_1_0_currency_mapping(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """真实 27.1.1 存档：索引 7 可读，但不得沿用 27.1.0 的 EUR 校准。"""
    _write_pref(
        tmp_path,
        selected=7,
        last_saved="C:/Users/hukun/Documents/Sports Interactive/Football Manager 27/games/hu kun-布莱顿.fm",
    )
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))

    snapshot = fm_preferences.read_currency_preference(game_build="27.1.1+2511875")
    assert snapshot.available is True
    assert snapshot.selected_currency_index == 7
    assert snapshot.currency_index == 0
    assert snapshot.last_saved_game is not None and "布莱顿" in snapshot.last_saved_game
    assert snapshot.detected_iso is None
    assert snapshot.mapping_status == fm_preferences.MAPPING_UNRESOLVED
    assert snapshot.mapping_resolution["status"] == "BUILD_MISMATCH"


def test_second_real_calibration_point_from_in_game_switch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """真实切换证据：游戏内 7→0，用户确认切换后为英镑。"""
    _write_pref(tmp_path, selected=0)
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    snapshot = fm_preferences.read_currency_preference(
        game_build=calibration.CALIBRATED_BUILD
    )
    assert snapshot.selected_currency_index == 0
    assert snapshot.detected_iso == "GBP"
    assert snapshot.mapping_resolution["status"] == "VERIFIED"


def test_uncalibrated_index_never_guessed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_pref(tmp_path, selected=8)
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))

    snapshot = fm_preferences.read_currency_preference(
        game_build=calibration.CALIBRATED_BUILD
    )
    assert snapshot.selected_currency_index == 8
    assert snapshot.detected_iso is None
    assert snapshot.mapping_resolution["status"] == "NO_CALIBRATION"


def test_record_calibration_unlocks_index_for_same_build(db: Session) -> None:
    calibration.record_calibration(
        db,
        index=8,
        iso="GBP",
        game_build=calibration.CALIBRATED_BUILD,
        source="local_calibration",
        method="测试：用户确认切换后索引 8 为英镑",
    )
    db.commit()
    resolved = calibration.resolve_index(
        8, game_build=calibration.CALIBRATED_BUILD, db=db
    )
    assert resolved.verified is True
    assert resolved.iso == "GBP"
    # 构建不匹配时不得外推
    other = calibration.resolve_index(8, game_build="28.0.0+1", db=db)
    assert other.verified is False


def test_monitor_detects_change_and_keeps_last_valid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_pref(tmp_path, selected=7)
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", "Z:/definitely/missing")
    mon = monitor.CurrencyPreferenceMonitor()

    first = mon.poll()
    assert first["changed"] is True  # 首次读取即建立基线
    assert mon.poll()["changed"] is False

    _write_pref(tmp_path, selected=8)
    changed = mon.poll()
    assert changed["changed"] is True
    assert changed["selected_currency_index"] == 8

    (tmp_path / "selected_currency.xml").unlink()
    (tmp_path / "currency.xml").unlink()
    after_invalid = mon.poll()
    assert after_invalid["changed"] is False
    assert after_invalid["kept_previous"] is True
    assert mon.snapshot()["last_valid"]["selected_currency_index"] == 8


def _new_save(db: Session, name: str, build: str) -> FmSave:
    from app.models import User

    user = db.scalar(select(User).where(User.username == "local"))
    if user is None:
        user = User(username="local", display_name="本地用户")
        db.add(user)
        db.flush()
    row = FmSave(user_id=user.id, name=name, game_version="FM27", game_build=build, is_active=True)
    db.add(row)
    db.commit()
    return row


def test_apply_to_save_respects_scope_and_build(
    db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_pref(tmp_path, selected=7, last_saved="C:/games/test.fm")
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    mon = monitor.CurrencyPreferenceMonitor()
    mon.poll()

    save = _new_save(db, "test", calibration.CALIBRATED_BUILD)
    applied = mon.apply_to_save(db, save)
    db.commit()
    assert applied["applied"] is True
    assert applied["currency"] == "EUR"
    profile = db.scalar(
        select(SaveCurrencyProfile).where(SaveCurrencyProfile.fm_save_id == save.id)
    )
    assert profile is not None
    assert profile.currency == "EUR"
    assert profile.source == "fm27_preferences"

    # 存档名不匹配：不得跨存档应用
    other = _new_save(db, "other-save", calibration.CALIBRATED_BUILD)
    rejected = mon.apply_to_save(db, other)
    assert rejected["applied"] is False
    assert "另一个存档" in rejected["reason"]

    # 构建不匹配：保持未知
    old = _new_save(db, "test", "28.0.0+1")
    mismatch = mon.apply_to_save(db, old)
    assert mismatch["applied"] is False


def test_apply_does_not_override_user_declared_currency(
    db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_pref(tmp_path, selected=7, last_saved="C:/games/test.fm")
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    mon = monitor.CurrencyPreferenceMonitor()
    mon.poll()
    save = _new_save(db, "test", calibration.CALIBRATED_BUILD)
    db.add(
        SaveCurrencyProfile(
            fm_save_id=save.id,
            currency="USD",
            status="CONFIRMED",
            source="user_declared",
            evidence_json="{}",
        )
    )
    db.commit()
    result = mon.apply_to_save(db, save)
    assert result["applied"] is False
    assert "人工证据" in result["reason"]


def test_batch_rate_series_matches_per_query_resolution(db: Session) -> None:
    """批量预加载历史汇率必须与逐次查询结果一致（按交易日取快照）。"""
    db.add_all(
        [
            CurrencyRateSnapshot(
                base_currency="EUR",
                effective_date=date(2027, 1, 1),
                rates_json='{"GBP": "0.85"}',
                source="test",
                fetched_at=datetime(2027, 1, 1, 8, 0, 0),
            ),
            CurrencyRateSnapshot(
                base_currency="EUR",
                effective_date=date(2027, 6, 1),
                rates_json='{"GBP": "0.90"}',
                source="test",
                fetched_at=datetime(2027, 6, 1, 8, 0, 0),
            ),
        ]
    )
    db.commit()
    series = engine.load_snapshot_series(db, "EUR")
    assert [item.effective_date for item in series] == [
        date(2027, 6, 1),
        date(2027, 1, 1),
    ]
    per_query = engine.resolve_rate(db, "GBP", on_date=date(2027, 3, 1))
    batched = engine.resolve_rate(
        db, "GBP", on_date=date(2027, 3, 1), series=series
    )
    assert per_query.rate == batched.rate == Decimal("0.85")
    assert per_query.rate_date == batched.rate_date == date(2027, 1, 1)
    # 早于所有快照：不得使用未来汇率
    missing = engine.resolve_rate(
        db, "GBP", on_date=date(2026, 12, 1), series=series
    )
    assert missing.rate is None
