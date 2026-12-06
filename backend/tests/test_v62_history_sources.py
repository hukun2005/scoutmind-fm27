"""V6.2 历史转会数据源突破：分区盘点与历史结构解码测试。

真实存档测试在本机存在时运行，CI 缺失存档时跳过（不伪造 PASS）。
"""

from __future__ import annotations

import os
import struct
from pathlib import Path

import pytest

from app.services.fm27_transfer_forensics.history_sources import (
    HISTORY_NOT_PERSISTED,
    PERSON_RECORD_HISTORY_ROW_BYTES,
    SOURCE_EXISTS_BUT_NOT_PARSED,
    SOURCE_NOT_FOUND,
    SOURCE_PARTIALLY_AVAILABLE,
    SOURCE_VERIFIED,
    HistoryStructureError,
    candidate_status,
    decode_person_history_index,
    decode_person_history_rows,
    inventory_candidates,
    probe_person_history,
)
from app.services.fm27_transfer_forensics.save_section_scanner import read_section
from app.services.fm27_transfer_forensics.transfer_record_discovery import walk_transfer_rows

BRIGHTON = Path(
    r"C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-布莱顿.fm"
)
EVERTON = Path(
    r"C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-埃弗顿.fm"
)

SAVE_TESTS = pytest.mark.skipif(
    os.environ.get("SCOUTMIND_SKIP_REAL_SAVES") == "1",
    reason="真实存档验收在本地/专用验收环境运行",
)


def _row(year: int, filler: int = 0) -> bytes:
    row = bytearray(PERSON_RECORD_HISTORY_ROW_BYTES)
    struct.pack_into("<H", row, 0, filler)
    struct.pack_into("<H", row, 2, year)
    return bytes(row)


def _u32(value: int) -> bytes:
    return struct.pack("<I", value)


def _synthetic_archive(years: list[int]) -> bytes:
    return b"\x03\x01tmc.\x02\x00" + b"".join(_row(year) for year in years)


def _synthetic_index(groups: list[list[int]], unit: int = 42, footer: bytes = b"\x02\x00") -> bytes:
    """按 ``words(adjacent=True)`` 的差分规则构造索引。"""

    out = bytearray(b"\x03\x01tad.\x04\x00")
    out += _u32(0)  # singles
    out += _u32(len(groups))
    for group in groups:
        out += _u32(len(group))
        previous = 0
        for value in group:
            out += _u32((value - previous) & 0xFFFFFFFF)
            previous = value
    out += _u32(0)  # free
    out += _u32(unit)
    out += footer
    return bytes(out)


def test_index_round_trip() -> None:
    index_bytes = _synthetic_index([[0, 42, 84], [126]])
    index = decode_person_history_index(index_bytes)
    assert index.groups == ((0, 42, 84), (126,))
    assert index.unit_bytes == 42
    assert index.footer == b"\x02\x00"
    assert index.unit_count == 4


def test_index_rejects_wrong_unit() -> None:
    with pytest.raises(HistoryStructureError):
        decode_person_history_index(_synthetic_index([[0]], unit=152))


def test_index_rejects_wrong_footer() -> None:
    with pytest.raises(HistoryStructureError):
        decode_person_history_index(_synthetic_index([[0]], footer=b"\x06\x00"))


def test_rows_require_exact_coverage() -> None:
    index = decode_person_history_index(_synthetic_index([[0, 42]]))
    archive = _synthetic_archive([2019, 2024])  # 2 rows -> OK
    probe = decode_person_history_rows(archive, index)
    assert probe.archive_records == 2
    assert probe.exact_coverage
    assert probe.year_histogram == {2019: 1, 2024: 1}

    with pytest.raises(HistoryStructureError):
        decode_person_history_rows(_synthetic_archive([2024]), index)


def test_rows_reject_bad_header() -> None:
    index = decode_person_history_index(_synthetic_index([[0]]))
    bad = b"\x03\x01tad.\x02\x00" + _row(2024)
    with pytest.raises(HistoryStructureError):
        decode_person_history_rows(bad, index)


def test_candidate_status_labels() -> None:
    class Entry:
        def __init__(self, name: str, size: int) -> None:
            self.name = name
            self.decompressed_size = size

    assert candidate_status(Entry("trade_man", 46), probe=None) == HISTORY_NOT_PERSISTED
    assert candidate_status(Entry("x", 0), probe=None) == SOURCE_NOT_FOUND
    assert (
        candidate_status(Entry("person_record_history_dt", 100), probe=None)
        == SOURCE_EXISTS_BUT_NOT_PARSED
    )
    assert candidate_status(Entry("transfer_man", 100), probe=None) == SOURCE_PARTIALLY_AVAILABLE


@SAVE_TESTS
@pytest.mark.parametrize("save", [BRIGHTON, EVERTON])
def test_real_save_person_history_structure(save: Path) -> None:
    if not save.exists():
        pytest.skip(f"真实存档不存在：{save.name}")
    probe = probe_person_history(save)
    assert probe.unit_bytes == PERSON_RECORD_HISTORY_ROW_BYTES
    assert probe.exact_coverage
    assert probe.archive_records > 0
    assert probe.index_groups > 0
    assert probe.year_min is not None and probe.year_max is not None
    # 年份必须是合理游戏年份，且覆盖当前档期附近。
    assert 1900 <= probe.year_min <= probe.year_max <= 2200
    assert probe.year_max >= 2026


@SAVE_TESTS
@pytest.mark.parametrize("save", [BRIGHTON, EVERTON])
def test_real_save_candidate_inventory(save: Path) -> None:
    if not save.exists():
        pytest.skip(f"真实存档不存在：{save.name}")
    names = {entry.name for entry in inventory_candidates(save)}
    assert "transfer_man" in names
    assert "person_record_history_dt" in names
    assert "trade_man" in names


@SAVE_TESTS
def test_brighton_completed_transfers_are_current_window_only() -> None:
    """Brighton 档期前已结束窗口不应有 transfer_man 已完成行（滚动账本证据）。"""

    if not BRIGHTON.exists():
        pytest.skip("Brighton 真实存档不存在")
    walk = walk_transfer_rows(read_section(BRIGHTON, "transfer_man"))
    completed_dates = {
        row.transfer_date
        for row in walk.rows
        if row.kind in (2, 3) and row.status_code == 20 and row.transfer_date
    }
    assert completed_dates, "当前窗口应有已完成交易"
    # 2025/26 夏窗与冬窗（已结束）不应出现在滚动账本里。
    from datetime import date

    old = [d for d in completed_dates if d < date(2026, 6, 1)]
    assert old == []
