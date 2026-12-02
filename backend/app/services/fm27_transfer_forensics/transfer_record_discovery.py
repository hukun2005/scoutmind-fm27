"""``transfer_man`` 原始行遍历（只读）。

复用 fmsave 已验证的行边界解析，但遍历主列表中的**全部行**，
而不是只保留执教俱乐部 + 活跃报价。分区分辨率不足时抛错，不猜测。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date
from struct import Struct
from typing import Iterator

from .constants import (
    CLAUSE_APPEARANCE,
    CLAUSE_INSTALLMENT,
    CLAUSE_INTERNATIONAL_APPEARANCE,
    CLAUSE_SELL_ON_PROFIT,
    PRIMARY_COUNT_AT,
    PRIMARY_START,
    ROW_TAG,
    SECTION_TAG,
    TERMS_CONFIRMED_NONE,
    TERMS_NOT_STORED,
    TERMS_PARTIAL,
    TERMS_READ_COMPLETE,
)
from .save_section_scanner import section_schema

_U32 = Struct("<I")


@dataclass(frozen=True, slots=True)
class RawTerms:
    """一条交易行里真实存在的条款块解析结果。

    ``status`` 使用 ``TERMS_*`` 常量。``present=False`` 表示行里没有条款块，
    **不能**据此断言“没有条款”，只能标记 NOT_STORED。
    """

    present: bool = False
    status: str = TERMS_NOT_STORED
    installments: tuple[tuple[int, int, int], ...] = ()  # (总额, 期数, 间隔月数)
    appearance_fees: tuple[tuple[int, int], ...] = ()  # (金额, 出场次数)
    international_appearance_fees: tuple[tuple[int, int], ...] = ()
    sell_on_profit_percent: int | None = None
    error: str | None = None

    def clause_counts(self) -> dict[str, int]:
        return {
            CLAUSE_INSTALLMENT: len(self.installments),
            CLAUSE_APPEARANCE: len(self.appearance_fees),
            CLAUSE_INTERNATIONAL_APPEARANCE: len(self.international_appearance_fees),
            CLAUSE_SELL_ON_PROFIT: 1 if self.sell_on_profit_percent else 0,
        }


@dataclass(frozen=True, slots=True)
class RawTransferRow:
    ordinal: int
    offset: int
    end: int
    kind: int
    status_code: int | None
    person_selector: int | None
    buyer_team_id: int | None
    seller_team_id: int | None
    registration_team_id: int | None
    fee_raw: int | None
    submitted_on: date | None
    transfer_date: date | None
    terms: RawTerms
    row_sha256: str
    fields_available: bool

    @property
    def row_size(self) -> int:
        return self.end - self.offset

    def to_dict(self) -> dict[str, object]:
        return {
            "ordinal": self.ordinal,
            "offset": self.offset,
            "size": self.row_size,
            "kind": self.kind,
            "status_code": self.status_code,
            "person_selector": self.person_selector,
            "buyer_team_id": self.buyer_team_id,
            "seller_team_id": self.seller_team_id,
            "registration_team_id": self.registration_team_id,
            "fee_raw": self.fee_raw,
            "submitted_on": str(self.submitted_on) if self.submitted_on else None,
            "transfer_date": str(self.transfer_date) if self.transfer_date else None,
            "terms_status": self.terms.status,
            "clause_counts": self.terms.clause_counts(),
            "row_sha256": self.row_sha256,
            "fields_available": self.fields_available,
        }


@dataclass
class RowWalk:
    """一次完整遍历的结果与统计。"""

    schema: int | None
    declared_rows: int
    bytes_total: int
    rows: list[RawTransferRow] = field(default_factory=list)
    empty_slots: int = 0
    error: str | None = None

    @property
    def parsed_rows(self) -> int:
        return len(self.rows)

    def kind_counts(self) -> dict[int, int]:
        counts: dict[int, int] = {}
        for row in self.rows:
            counts[row.kind] = counts.get(row.kind, 0) + 1
        return dict(sorted(counts.items()))

    def status_counts(self, kind: int | None = None) -> dict[int, int]:
        counts: dict[int, int] = {}
        for row in self.rows:
            if kind is not None and row.kind != kind:
                continue
            if row.status_code is None:
                continue
            counts[row.status_code] = counts.get(row.status_code, 0) + 1
        return dict(sorted(counts.items()))


def _transfer_helpers():
    """延迟导入 fmsave 的内部行解析器；缺失时给出明确错误。"""

    try:
        from fmsave.readers import transfer_offers as module
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"fmsave transfer_offers reader 不可用：{exc}") from exc
    return module


def _safe_date(value: object) -> date | None:
    if isinstance(value, date) and value.year > 1900:
        return value
    return None


def _row_terms(module, data: bytes, offset: int, end: int, kind: int) -> RawTerms:
    if kind != 2:
        return RawTerms()
    try:
        flag_at = module._transfer_terms_flag_at(data, offset, "transfer_man")
        if data[flag_at] == 0:
            return RawTerms()
        installments, appearance, international = module._bid_fees(data, flag_at, "transfer_man")
        sell_on = module._next_sale_profit_percent(data, flag_at, end)
        has_any = bool(installments or appearance or international or sell_on)
        return RawTerms(
            present=True,
            status=TERMS_READ_COMPLETE if has_any else TERMS_CONFIRMED_NONE,
            installments=tuple(
                (item.fee, item.count, item.interval_months) for item in installments
            ),
            appearance_fees=tuple((item.fee, item.appearances) for item in appearance),
            international_appearance_fees=tuple(
                (item.fee, item.appearances) for item in international
            ),
            sell_on_profit_percent=sell_on,
        )
    except Exception as exc:  # noqa: BLE001 - 单行条款失败不能中断整体账本
        return RawTerms(present=True, status=TERMS_PARTIAL, error=f"{type(exc).__name__}: {exc}")


def walk_transfer_rows(data: bytes) -> RowWalk:
    """遍历 ``transfer_man`` 主列表的每一行。"""

    if not data.startswith(SECTION_TAG):
        raise ValueError("transfer_man 分区头不匹配，拒绝解析")
    module = _transfer_helpers()
    schema = section_schema(data)
    declared = _U32.unpack_from(data, PRIMARY_COUNT_AT)[0]
    walk = RowWalk(schema=schema, declared_rows=declared, bytes_total=len(data))
    cursor = PRIMARY_START
    for ordinal in range(declared):
        if cursor >= len(data):
            walk.error = f"第 {ordinal} 行前数据提前结束"
            break
        if data[cursor] == 0:
            walk.empty_slots += 1
            cursor += 1
            continue
        kind = data[cursor]
        try:
            end = module._row_end(data, cursor, "transfer_man")
        except Exception as exc:  # noqa: BLE001
            walk.error = f"第 {ordinal} 行边界解析失败：{type(exc).__name__}: {exc}"
            break
        fields_available = kind in (2, 3) and data.startswith(ROW_TAG, cursor + 1)
        person = buyer = seller = registration = fee = None
        status_code = None
        submitted_on = transfer_date = None
        terms = RawTerms()
        if fields_available:
            person, buyer, registration, fee = module._BID_FIELDS.unpack_from(
                data, cursor + module._PERSON_SELECTOR_AT
            )
            seller = _U32.unpack_from(data, cursor + module._SELLER_TEAM_AT)[0]
            status_code = data[cursor + module._STATUS_AT]
            submitted_on = _safe_date(module.decode_date(data, cursor + module._SUBMITTED_DATE_AT))
            transfer_date = _safe_date(module.decode_date(data, cursor + module._TRANSFER_DATE_AT))
            terms = _row_terms(module, data, cursor, end, kind)
        walk.rows.append(
            RawTransferRow(
                ordinal=ordinal,
                offset=cursor,
                end=end,
                kind=kind,
                status_code=status_code,
                person_selector=person,
                buyer_team_id=buyer,
                seller_team_id=seller,
                registration_team_id=registration,
                fee_raw=fee,
                submitted_on=submitted_on,
                transfer_date=transfer_date,
                terms=terms,
                row_sha256=hashlib.sha256(data[cursor:end]).hexdigest(),
                fields_available=fields_available,
            )
        )
        cursor = end
    return walk


def iter_transfer_rows(data: bytes) -> Iterator[RawTransferRow]:
    """生成器版本（调用方自行处理错误）。"""

    yield from walk_transfer_rows(data).rows
