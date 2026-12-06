"""V6.2 历史转会数据源突破：分区盘点与历史结构只读探测。

本模块只做两件事，且全部只读、不写存档、不写数据库：

1. 盘点存档容器里的**全部**分区，标出哪些被现有 Reader 覆盖、哪些从未解析；
2. 对 FM27 新增发现的历史结构做**结构性**校验，并如实给出证据等级。

严格区分（任务书 §7）：

* ``SOURCE_NOT_FOUND`` —— 不存在该分区；
* ``SOURCE_EXISTS_BUT_NOT_PARSED`` —— 分区存在，但字段语义未校准，禁止当作事实；
* ``SOURCE_PARTIALLY_AVAILABLE`` —— 结构可读，只能证明部分事实；
* ``SOURCE_VERIFIED`` —— 结构 + 字段语义都已在真实存档中验证；
* ``HISTORY_NOT_PERSISTED`` —— 存档本身不保存该历史字段。

关键结论（真实存档实测，见 docs/v6.2/）：

* ``transfer_man`` 只是**当前/未来**滚动账本，已结束窗口的行为 0（Brighton/Everton 双存档）；
* ``trade_man`` 为空；
* ``person_record_history_dt`` 是 42 字节定长、按人分组的真实历史结构，
  索引（``person_record_history_ls``）可精确还原；但剩余字段语义未校准，
  且**未发现任何费用/条款字段**，因此不得据此生成付费转会；
* ``person_db_changes`` / ``contract_man`` / ``news`` / ``tc_record_man`` 均非可验证的
  历史转会费用来源。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from struct import Struct
from typing import Any, Iterable

from .save_section_scanner import read_index, read_section_from_index, section_schema

SOURCE_NOT_FOUND = "SOURCE_NOT_FOUND"
SOURCE_EXISTS_BUT_NOT_PARSED = "SOURCE_EXISTS_BUT_NOT_PARSED"
SOURCE_PARTIALLY_AVAILABLE = "SOURCE_PARTIALLY_AVAILABLE"
SOURCE_VERIFIED = "SOURCE_VERIFIED"
HISTORY_NOT_PERSISTED = "HISTORY_NOT_PERSISTED"

#: 历史结构行宽（person_record_history_dt），实测 245,419 行 Brighton / 403,454 行 Everton。
PERSON_RECORD_HISTORY_ROW_BYTES = 42
#: 索引头 ``\\x03\\x01tad.\\x04\\x00`` 与 fmsave 的 season-history 索引同格式。
PERSON_RECORD_HISTORY_INDEX_HEADER = b"\x03\x01tad.\x04\x00"
#: 实测索引尾部 footer（不是 fmsave 已知的 ``\\x06\\x00``）。
PERSON_RECORD_HISTORY_INDEX_FOOTER = b"\x02\x00"

_U16 = Struct("<H")
_U32 = Struct("<I")

#: Reader 已覆盖的分区（fmsave 0.17.0 有专门 reader 或本项目已解析）。
_READER_COVERED = frozenset(
    {
        "transfer_man",
        "game_db",
        "game_info",
        "save_game_summary",
        "humans",
        "manager_manager",
        "interaction_manager",
        "injury_manager",
        "tactics_man",
        "training_man",
        "match_stats_cfg",
        "player_stats_hist_dt",
        "pl_hist_ls",
        "non_pl_hist_ls",
        "job_centre",
        "feeder_man",
    }
)

#: 候选历史来源的角色说明；``None`` 表示未列入候选。
_CANDIDATE_ROLES: dict[str, tuple[str, str]] = {
    "transfer_man": ("CURRENT_WINDOW_LEDGER", "现行转会账本，仅当前/未来窗口"),
    "trade_man": ("EMPTY_PLACEHOLDER", "46 字节占位，未保存任何交易"),
    "person_record_history_dt": ("PERSON_HISTORY_ARCHIVE", "按人分组的历史记录存档"),
    "person_record_history_ls": ("PERSON_HISTORY_INDEX", "上一分区的索引，可精确还原分组"),
    "person_db_changes": ("PERSON_CHANGE_LOG", "人员数据库变更日志，字段语义未校准"),
    "contract_man": ("CONTRACT_CHANGE_LOG", "合同变更日志（合同号 + 日期），不含球员/费用"),
    "tc_record_man": ("CLUB_RECORD_STORE", "俱乐部记录存储，非转会"),
    "tc_history_dt": ("CLUB_HISTORY_BY_DATE", "俱乐部按日期的历史记录，非转会"),
    "tc_league_history_dt": ("LEAGUE_HISTORY", "联赛历史，非转会"),
    "comp_history_dt": ("COMPETITION_HISTORY", "赛事历史，非转会"),
    "news": ("NEWS_STREAM", "二进制新闻流，无可读费用文本"),
    "used_player_data": ("PLAYER_USAGE_DATA", "球员使用数据，非转会"),
}


@dataclass(frozen=True, slots=True)
class SectionInventoryEntry:
    name: str
    decompressed_size: int
    schema: int | None
    tag: str
    reader_covered: bool
    role: str | None
    role_detail: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "decompressed_size": self.decompressed_size,
            "schema": self.schema,
            "tag": self.tag,
            "reader_covered": self.reader_covered,
            "role": self.role,
            "role_detail": self.role_detail,
        }


@dataclass(frozen=True, slots=True)
class PersonHistoryIndex:
    """``person_record_history_ls`` 的完整解码结果。

    ``groups[i]`` 是第 i 个人在 ``person_record_history_dt`` 正文（去掉 8 字节头）
    中的 42 字节行偏移；``unit_bytes`` 必须等于实测行宽，``footer`` 必须是实测尾标记，
    否则视为结构不匹配并抛错，不做猜测。
    """

    groups: tuple[tuple[int, ...], ...]
    singles: tuple[int, ...]
    free: tuple[int, ...]
    unit_bytes: int
    footer: bytes
    index_bytes_used: int

    @property
    def unit_count(self) -> int:
        return sum(len(group) for group in self.groups) + len(self.singles) + len(self.free)


@dataclass(frozen=True, slots=True)
class PersonHistoryProbe:
    section_bytes: int
    archive_bytes: int
    archive_records: int
    index_groups: int
    index_units: int
    unit_bytes: int
    footer_hex: str
    year_min: int | None
    year_max: int | None
    year_histogram: dict[int, int]
    #: 落在 10 万..5 亿区间的 4 字节窗口偏移。**未校准**，不能据此断言存在费用字段。
    large_value_offsets: tuple[int, ...]

    @property
    def exact_coverage(self) -> bool:
        return self.index_units == self.archive_records

    def to_dict(self) -> dict[str, Any]:
        return {
            "section_bytes": self.section_bytes,
            "archive_bytes": self.archive_bytes,
            "archive_records": self.archive_records,
            "index_groups": self.index_groups,
            "index_units": self.index_units,
            "unit_bytes": self.unit_bytes,
            "footer_hex": self.footer_hex,
            "year_min": self.year_min,
            "year_max": self.year_max,
            "year_histogram": dict(sorted(self.year_histogram.items())),
            "large_value_offsets": list(self.large_value_offsets),
            "exact_coverage": self.exact_coverage,
        }


class HistoryStructureError(ValueError):
    """历史分区结构与实测不一致时抛出；调用方必须降级而不是猜测。"""


def _tag(data: bytes) -> str:
    return data[:6].hex()


def inventory_sections(save_path: str | Path) -> list[SectionInventoryEntry]:
    """盘点存档全部分区；只读容器索引，不解压全部大分区。"""

    index = read_index(Path(save_path))
    entries: list[SectionInventoryEntry] = []
    for entry in index.entries:
        role, detail = _CANDIDATE_ROLES.get(entry.name, (None, None))
        entries.append(
            SectionInventoryEntry(
                name=entry.name,
                decompressed_size=int(entry.decompressed_size),
                schema=None,
                tag="",
                reader_covered=entry.name in _READER_COVERED,
                role=role,
                role_detail=detail,
            )
        )
    entries.sort(key=lambda item: item.name)
    return entries


def inventory_candidates(save_path: str | Path) -> list[SectionInventoryEntry]:
    """只返回候选历史来源，并补齐 schema / tag（需要解压该分区头）。"""

    index = read_index(Path(save_path))
    wanted = set(_CANDIDATE_ROLES)
    result: list[SectionInventoryEntry] = []
    for entry in index.entries:
        if entry.name not in wanted:
            continue
        role, detail = _CANDIDATE_ROLES[entry.name]
        try:
            data = read_section_from_index(index, entry.name)
        except Exception:  # noqa: BLE001 - 缺失分区如实标记 NOT_FOUND
            result.append(
                SectionInventoryEntry(
                    name=entry.name,
                    decompressed_size=0,
                    schema=None,
                    tag="",
                    reader_covered=entry.name in _READER_COVERED,
                    role=role,
                    role_detail=detail,
                )
            )
            continue
        result.append(
            SectionInventoryEntry(
                name=entry.name,
                decompressed_size=len(data),
                schema=section_schema(data),
                tag=_tag(data),
                reader_covered=entry.name in _READER_COVERED,
                role=role,
                role_detail=detail,
            )
        )
    result.sort(key=lambda item: (-item.decompressed_size, item.name))
    return result


def decode_person_history_index(data: bytes) -> PersonHistoryIndex:
    """解码 ``person_record_history_ls``（与 fmsave season-history 索引同格式）。

    结构：``header`` → ``singles``（u32 计数 + 值）→ ``list_count`` →
    ``list_count`` 个相邻差分列表 → ``free`` → ``unit_bytes`` → ``footer``。

    任何越界、unit 不符或尾部不符都抛 :class:`HistoryStructureError`，不返回部分结果。
    """

    if not data.startswith(PERSON_RECORD_HISTORY_INDEX_HEADER):
        raise HistoryStructureError("person_record_history_ls 索引头不匹配")
    position = len(PERSON_RECORD_HISTORY_INDEX_HEADER)
    end = len(data)

    def word() -> int:
        nonlocal position
        if position + 4 > end:
            raise HistoryStructureError("历史索引在读取 u32 时越界")
        value = _U32.unpack_from(data, position)[0]
        position += 4
        return value

    def words(*, adjacent: bool = False) -> tuple[int, ...]:
        count = word()
        if count > (end - position) // 4:
            raise HistoryStructureError("历史索引的计数越过分区末尾")
        values: list[int] = []
        previous = 0
        for _ in range(count):
            value = word()
            values.append((value + previous) & 0xFFFFFFFF if adjacent else value)
            previous = value
        return tuple(values)

    singles = words()
    list_count = word()
    if list_count > (end - position) // 4:
        raise HistoryStructureError("历史索引的分组数越过分区末尾")
    groups = tuple(words(adjacent=True) for _ in range(list_count))
    free = words()
    unit_bytes = word()
    if unit_bytes != PERSON_RECORD_HISTORY_ROW_BYTES:
        raise HistoryStructureError(
            f"历史存档行宽 {unit_bytes} != 实测 {PERSON_RECORD_HISTORY_ROW_BYTES}"
        )
    footer = data[position : position + len(PERSON_RECORD_HISTORY_INDEX_FOOTER)]
    if footer != PERSON_RECORD_HISTORY_INDEX_FOOTER:
        raise HistoryStructureError(f"历史索引尾部 {footer.hex()} 与实测不符")
    position += len(PERSON_RECORD_HISTORY_INDEX_FOOTER)
    return PersonHistoryIndex(
        groups=groups,
        singles=singles,
        free=free,
        unit_bytes=unit_bytes,
        footer=footer,
        index_bytes_used=position,
    )


def decode_person_history_rows(data: bytes, index: PersonHistoryIndex) -> PersonHistoryProbe:
    """校验 ``person_record_history_dt`` 与索引一一对应，并统计年份分布。

    只读取可验证的 ``year``（行偏移 +2 的 u16）；其余字段保持未解释。
    ``large_value_offsets`` 只是“可能出现大额数值”的字节窗口，**不能**证明存在费用字段：
    俱乐部/赛事 id 与标志位同样会落进该区间，字段语义未校准前一律按 UNVERIFIED 对待。
    """

    if not data.startswith(b"\x03\x01tmc.\x02\x00"):
        raise HistoryStructureError("person_record_history_dt 头部不匹配")
    archive = data[8:]
    if len(archive) % PERSON_RECORD_HISTORY_ROW_BYTES != 0:
        raise HistoryStructureError("person_record_history_dt 正文不是 42 字节整数倍")
    records = len(archive) // PERSON_RECORD_HISTORY_ROW_BYTES
    if records != index.unit_count:
        raise HistoryStructureError(
            f"历史存档 {records} 行 != 索引 {index.unit_count} 个单元"
        )

    year_histogram: dict[int, int] = {}
    large_value_offsets: set[int] = set()
    offsets = [*index.singles, *index.free]
    for group in index.groups:
        offsets.extend(group)
    for offset in offsets:
        row = archive[offset : offset + PERSON_RECORD_HISTORY_ROW_BYTES]
        if len(row) != PERSON_RECORD_HISTORY_ROW_BYTES:
            raise HistoryStructureError(f"索引偏移 {offset} 越过历史存档末尾")
        year = _U16.unpack_from(row, 2)[0]
        if 1900 <= year <= 2200:
            year_histogram[year] = year_histogram.get(year, 0) + 1
        for byte_offset in range(0, PERSON_RECORD_HISTORY_ROW_BYTES - 3):
            value = _U32.unpack_from(row, byte_offset)[0]
            if 100_000 <= value <= 500_000_000:
                large_value_offsets.add(byte_offset)
    return PersonHistoryProbe(
        section_bytes=len(data),
        archive_bytes=len(archive),
        archive_records=records,
        index_groups=len(index.groups),
        index_units=index.unit_count,
        unit_bytes=index.unit_bytes,
        footer_hex=index.footer.hex(),
        year_min=min(year_histogram) if year_histogram else None,
        year_max=max(year_histogram) if year_histogram else None,
        year_histogram=year_histogram,
        large_value_offsets=tuple(sorted(large_value_offsets)),
    )


def probe_person_history(save_path: str | Path) -> PersonHistoryProbe:
    index_bytes = read_section(save_path, "person_record_history_ls")
    archive_bytes = read_section(save_path, "person_record_history_dt")
    index = decode_person_history_index(index_bytes)
    return decode_person_history_rows(archive_bytes, index)


def read_section(save_path: str | Path, name: str) -> bytes:
    """读取并解压一个分区（薄封装，便于测试注入）。"""

    index = read_index(Path(save_path))
    return read_section_from_index(index, name)


def candidate_status(entry: SectionInventoryEntry, *, probe: PersonHistoryProbe | None) -> str:
    """按真实结构证据给候选来源定级，不允许把结构存在说成数据可用。"""

    if entry.decompressed_size == 0:
        return SOURCE_NOT_FOUND
    if entry.name == "transfer_man":
        # 结构已验证，但只覆盖当前窗口；历史窗口另由调用方判定为 NOT_PERSISTED。
        return SOURCE_PARTIALLY_AVAILABLE
    if entry.name == "person_record_history_dt":
        # 结构可校验，但剩余字段语义未校准：只能算“存在未解析”，不得当作事实来源。
        return SOURCE_EXISTS_BUT_NOT_PARSED
    if entry.name == "person_record_history_ls":
        return SOURCE_VERIFIED if probe and probe.exact_coverage else SOURCE_EXISTS_BUT_NOT_PARSED
    if entry.name in ("trade_man",):
        return HISTORY_NOT_PERSISTED
    return SOURCE_EXISTS_BUT_NOT_PARSED


def iter_history_candidates(entries: Iterable[SectionInventoryEntry]) -> Iterable[SectionInventoryEntry]:
    return (entry for entry in entries if entry.role is not None)
