"""V4.5.5 货币偏好数据源测试：只读、指纹变化、映射未校准不猜测。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.services.currency import fm_preferences


def _write_pref(directory: Path, selected: int, currency: int = 0) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "selected_currency.xml").write_text(
        f'<?xml version="1.0"?>\n<record>\n  <integer id="value" value="{selected}"/>\n</record>\n',
        encoding="utf-8",
    )
    (directory / "currency.xml").write_text(
        f'<?xml version="1.0"?>\n<record>\n  <integer id="value" value="{currency}"/>\n</record>\n',
        encoding="utf-8",
    )
    (directory / "negative_currency_format.xml").write_text(
        '<record>\n  <integer id="value" value="0"/>\n</record>\n', encoding="utf-8"
    )
    (directory / "last_saved_game.xml").write_text(
        '<record>\n  <string id="value">C:/saves/test.fm</string>\n</record>\n',
        encoding="utf-8",
    )


def test_reads_real_preference_files_without_guessing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_pref(tmp_path, selected=7)
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))

    snapshot = fm_preferences.read_currency_preference()

    assert snapshot.available is True
    assert snapshot.selected_currency_index == 7
    assert snapshot.currency_index == 0
    assert snapshot.last_saved_game == "C:/saves/test.fm"
    assert snapshot.fingerprint is not None
    assert snapshot.mapping_status == fm_preferences.MAPPING_UNRESOLVED
    # 映射未校准：绝不能把索引猜成任何 ISO 币种。
    assert snapshot.detected_iso is None


def test_fingerprint_changes_when_game_currency_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_pref(tmp_path, selected=7)
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, str(tmp_path))
    before = fm_preferences.read_currency_preference().fingerprint

    # 模拟玩家在游戏内切换到另一货币（值变化 + mtime 变化）。
    os.utime(tmp_path / "selected_currency.xml", (1_800_000_000, 1_800_000_000))
    _write_pref(tmp_path, selected=8)
    after = fm_preferences.read_currency_preference()

    assert after.selected_currency_index == 8
    assert after.fingerprint != before
    assert after.detected_iso is None


def test_missing_preferences_returns_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(fm_preferences.ENV_PREFERENCES_DIR, "Z:/definitely/missing")
    monkeypatch.setenv("LOCALAPPDATA", "Z:/definitely/missing")

    snapshot = fm_preferences.read_currency_preference()

    assert snapshot.available is False
    assert snapshot.detected_iso is None
    assert snapshot.mapping_status == fm_preferences.MAPPING_UNRESOLVED
