"""V4.5.2 游戏内转会历史直采测试（全部为 SIMULATED 合成数据）。

真实 FM27 截图回放与实机导航由 ``scripts/game_transfer_collector_cli.py`` 单独执行，
并在 ``docs/v4.5.2/REAL_TRANSFER_CAPTURE_REPORT.md`` 中记录真实证据。
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from app.services.game_transfer_history.checkpoint import CheckpointStore, page_key
from app.services.game_transfer_history.discovery import default_discovery_report
from app.services.game_transfer_history.import_coordinator import dedupe_key, verified_rows
from app.services.game_transfer_history.models import (
    Confidence,
    OcrLine,
    PageMeta,
    ParsedTransferRow,
    VerificationStatus,
)
from app.services.game_transfer_history.money import parse_money, split_primary_and_potential
from app.services.game_transfer_history.page_detector import (
    compact,
    detect_end_of_list,
    detect_page,
    detect_sections,
    page_fingerprint,
)
from app.services.game_transfer_history.row_parser import (
    normalize_person_name,
    parse_transfer_date,
    parse_transfer_page,
)
from app.services.game_transfer_history.safety import Action, SafetyGate, SafetyViolation
from app.services.game_transfer_history.validator import validate_rows


def _line(text, x, y, w=80, h=20):
    return OcrLine(text=text, x=x, y=y, width=w, height=h)


def _simulated_page():
    """模拟真实页面布局（比例与 2560x1600 的埃弗顿转会历史页一致）。"""

    return [
        _line("转会历史", 173, 248, 82),
        _line("转入（2）", 118, 325, 91, 23),
        _line("€146亿", 118, 365, 78, 23),
        _line("日期", 66, 420, 32, 16),
        _line("球员", 242, 420, 34, 17),
        _line("转自", 563, 420, 33, 17),
        _line("费用", 1655, 419, 33, 17),
        _line("2027一6一15", 64, 467, 85, 15),
        _line("拉扬", 263, 466, 40, 20),
        _line("伯恩茅斯", 562, 465, 108, 21),
        _line("C5100万", 1649, 467, 120, 20),
        _line("2027一7．21", 64, 576, 80, 15),
        _line("丹尼尔，斯文松", 263, 574, 129, 20),
        _line("多特蒙德足球俱乐部", 559, 573, 216, 20),
        _line("C2250万", 1649, 575, 90, 18),
        _line("转出（1）", 118, 938, 96, 23),
        _line("日期", 66, 1033, 32, 16),
        _line("球员", 242, 1032, 34, 17),
        _line("转至", 563, 1032, 34, 17),
        _line("费用", 1655, 1032, 33, 17),
        _line("2027一6一30", 64, 1079, 92, 15),
        _line("基尔南，德斯布里．霍尔", 263, 1077, 198, 20),
        _line("诺丁汉森林", 564, 1077, 127, 21),
        _line("C3000万囤3750万）", 1649, 1067, 183, 20),
        _line("租借", 1649, 1242, 40, 20),
        _line("2027一8一5", 64, 1244, 79, 15),
        _line("阿马里，莫塞斯", 263, 1242, 129, 20),
        _line("弗利特伍德镇", 557, 1240, 155, 24),
    ]


class TestMoneyParsing:
    @pytest.mark.parametrize(
        ("text", "amount", "currency"),
        [
            ("€10M", 10_000_000, "EUR"),
            ("£10.5m", 10_500_000, "GBP"),
            ("€500K", 500_000, "EUR"),
            ("€6100万", 61_000_000, "EUR"),
            ("€2250万", 22_500_000, "EUR"),
        ],
    )
    def test_known_amounts(self, text, amount, currency):
        parsed = parse_money(text)
        assert parsed.amount == amount
        assert parsed.currency == currency

    def test_cjk_spacing_is_ignored(self):
        assert parse_money("€ 61 00 万").amount == 61_000_000

    def test_undisclosed_is_null_not_zero(self):
        parsed = parse_money("未披露")
        assert parsed.amount is None
        assert parsed.kind == "undisclosed"

    def test_free_transfer_is_explicit_zero(self):
        parsed = parse_money("自由转会")
        assert parsed.amount == 0.0
        assert parsed.kind == "free"

    def test_loan_has_no_automatic_fee(self):
        parsed = parse_money("租借")
        assert parsed.amount is None
        assert parsed.kind == "loan"

    def test_bare_zero_is_unknown(self):
        assert parse_money("0").amount is None
        assert parse_money("0").kind == "unknown"

    def test_yi_without_decimal_is_ambiguous(self):
        parsed = parse_money("€146亿")
        assert parsed.amount == 14_600_000_000
        assert parsed.ambiguous is True

    def test_ocr_symbol_c_is_ambiguous(self):
        parsed = parse_money("C5100万")
        assert parsed.amount == 51_000_000
        assert parsed.currency == "GBP"
        assert parsed.ambiguous is True

    def test_split_primary_and_potential(self):
        primary, potential = split_primary_and_potential("€6100万(€7400万)")
        assert primary == "€6100万"
        assert potential == "€7400万"


class TestPageDetection:
    def test_transfer_history_detected(self):
        result = detect_page(_simulated_page())
        assert result.page_type.value == "TRANSFER_HISTORY"
        assert result.confidence >= 0.9
        assert result.season is None

    def test_manager_home_is_not_transfer_page(self):
        result = detect_page([_line("经理中心", 233, 31, 94), _line("消息", 70, 213, 40)])
        assert result.page_type.value == "MANAGER_HOME"

    def test_fingerprint_changes_with_content(self):
        first = page_fingerprint(_simulated_page())
        modified = _simulated_page() + [_line("多出来的一行", 300, 700)]
        assert first != page_fingerprint(modified)

    def test_compact_removes_cjk_spaces(self):
        assert compact("转 会 历 史") == "转会历史"

    def test_end_of_list(self):
        assert detect_end_of_list([_line("没有可显示的转会", 500, 500)]) is True

    def test_sections_order(self):
        sections = detect_sections(_simulated_page())
        assert [name for name, _ in sections] == ["in", "out"]


class TestRowParsing:
    def test_rows_parsed_with_direction_and_fees(self):
        rows = parse_transfer_page(
            _simulated_page(),
            page_width=2560,
            meta=PageMeta(scope="club", scope_ref="埃弗顿足球俱乐部", season="2027/28"),
            page_club_name="埃弗顿足球俱乐部",
        )
        assert len(rows) == 4
        incoming = rows[0]
        assert incoming.direction == "in"
        assert incoming.player_name == "拉扬"
        assert incoming.from_club_name == "伯恩茅斯"
        assert incoming.to_club_name == "埃弗顿足球俱乐部"
        assert incoming.transfer_date == date(2027, 6, 15)
        assert incoming.fee_amount == 51_000_000
        assert incoming.fee_currency == "EUR"  # OCR 的 C 由页面币种纠正
        assert incoming.transfer_type == "permanent"

        outgoing = rows[2]
        assert outgoing.direction == "out"
        assert outgoing.from_club_name == "埃弗顿足球俱乐部"
        assert outgoing.to_club_name == "诺丁汉森林"
        assert outgoing.fee_amount == 30_000_000
        assert outgoing.potential_fee_amount == 37_500_000

    def test_loan_row_not_counted_as_permanent(self):
        rows = parse_transfer_page(
            _simulated_page(),
            page_width=2560,
            meta=PageMeta(scope="club", scope_ref="埃弗顿足球俱乐部", season="2027/28"),
            page_club_name="埃弗顿足球俱乐部",
        )
        loan = rows[-1]
        assert loan.transfer_type == "loan"
        assert loan.fee_amount is None

    def test_date_normalization(self):
        assert parse_transfer_date("2027一6一15") == date(2027, 6, 15)
        assert parse_transfer_date("2027．7.21") == date(2027, 7, 21)
        assert parse_transfer_date("无日期") is None

    def test_person_name_normalization(self):
        assert normalize_person_name("丹尼尔，斯文松") == "丹尼尔·斯文松"
        assert normalize_person_name("基尔南，德斯布里．霍尔") == "基尔南·德斯布里·霍尔"

    def test_no_rows_on_non_transfer_text(self):
        assert parse_transfer_page([_line("经理中心", 200, 30)], page_width=2560, meta=PageMeta()) == []

    def test_validation_counts(self):
        rows = parse_transfer_page(
            _simulated_page(),
            page_width=2560,
            meta=PageMeta(scope="club", scope_ref="埃弗顿足球俱乐部", season="2027/28"),
            page_club_name="埃弗顿足球俱乐部",
        )
        validation = validate_rows(rows)
        assert validation.total_rows == 4
        assert validation.verified + validation.partial == 4


class TestCheckpoint:
    def test_page_key_is_stable(self):
        key1 = page_key("s1", season="2027/28", window=None, scope="club", page_index=0, fingerprint="abcdef1234567890")
        key2 = page_key("s1", season="2027/28", window=None, scope="club", page_index=0, fingerprint="abcdef1234567890")
        assert key1 == key2

    def test_mark_and_reload(self, tmp_path: Path):
        path = tmp_path / "cp.json"
        store = CheckpointStore.load(path)
        key = page_key("s1", season="2027/28", window=None, scope="club", page_index=0, fingerprint="x")
        assert store.is_page_done(key) is False
        store.mark_page(key, "done", rows=4)
        assert store.is_page_done(key) is True

        reloaded = CheckpointStore.load(path)
        assert reloaded.is_page_done(key) is True

    def test_item_retry_increments(self, tmp_path: Path):
        store = CheckpointStore.load(tmp_path / "cp.json")
        store.mark_item("club:everton", "failed", error="timeout")
        store.mark_item("club:everton", "failed", error="timeout")
        assert store.data["items"]["club:everton"]["attempts"] == 2
        assert store.item_status("club:everton") == "failed"

    def test_summary_counts(self, tmp_path: Path):
        store = CheckpointStore.load(tmp_path / "cp.json")
        store.mark_page("a", "done")
        store.mark_page("b", "failed")
        summary = store.summary()
        assert summary["pages_total"] == 2
        assert summary["pages_done"] == 1
        assert summary["pages_failed"] == 1


class TestSafety:
    def test_read_only_actions_allowed(self):
        gate = SafetyGate()
        for action in (Action.CAPTURE, Action.OPEN_MENU, Action.NEXT_PAGE, Action.SELECT_SEASON):
            gate.require(action)

    @pytest.mark.parametrize("action", [Action.BID, Action.SIGN, Action.SELL, Action.SAVE_GAME])
    def test_write_actions_rejected(self, action):
        gate = SafetyGate()
        with pytest.raises(SafetyViolation):
            gate.require(action)
        assert gate.violations

    def test_unknown_ui_recorded(self):
        gate = SafetyGate()
        gate.record_unknown_ui("未知弹窗")
        assert gate.violations[0]["action"] == "unknown_ui"


class TestDedupe:
    def _row(self):
        return ParsedTransferRow(
            player_name="拉扬",
            from_club_name="伯恩茅斯",
            to_club_name="埃弗顿足球俱乐部",
            transfer_date=date(2027, 6, 15),
            fee_amount=51_000_000,
            fee_currency="EUR",
            transfer_type="permanent",
            status="completed",
            confidence=Confidence.HIGH.value,
            verification_status=VerificationStatus.VERIFIED.value,
        )

    def test_same_transfer_same_key(self):
        assert dedupe_key(1, self._row()) == dedupe_key(1, self._row())

    def test_different_save_different_key(self):
        assert dedupe_key(1, self._row()) != dedupe_key(2, self._row())

    def test_different_date_different_key(self):
        row = self._row()
        row.transfer_date = date(2027, 6, 16)
        assert dedupe_key(1, self._row()) != dedupe_key(1, row)

    def test_verified_rows_filter(self):
        verified = self._row()
        low = self._row()
        low.verification_status = VerificationStatus.LOW.value
        assert verified_rows([verified, low]) == [verified]


class TestDiscovery:
    def test_live_observations_are_honest(self):
        report = default_discovery_report()
        payload = report.to_dict()
        statuses = {item["key"]: item["status"] for item in payload["capabilities"]}
        assert statuses["club_transfer_history"] == "VERIFIED"
        assert statuses["global_transfer_list"] == "UNSUPPORTED"
        assert statuses["summer_window"] == "UNVERIFIED"
        json.dumps(payload)  # 必须可序列化
