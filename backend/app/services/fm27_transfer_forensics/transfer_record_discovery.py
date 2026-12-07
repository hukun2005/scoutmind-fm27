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

#: 条款块中第 4/5 个列表的条目结构（与出场费同为 ``<BIB``，语义尚未校准）。
_EXTRA_FEE_TERM = Struct("<BIB")


@dataclass(frozen=True, slots=True)
class RawExtraFee:
    """条款块中尚未校准语义的 6 字节奖励项（list4/list5）。

    结构与出场费相同（tag + 金额 + 阈值），但 fmsave 未公开其语义；
    本类只保存真实原值，调用方必须以 UNVERIFIED 级别对待。
    """

    list_key: str
    tag: int
    fee: int
    threshold: int
    raw_hex: str


@dataclass(frozen=True, slots=True)
class RawTerms:
    """一条交易行里真实存在的条款块解析结果。

    ``status`` 使用 ``TERMS_*`` 常量。``present=False`` 表示行里没有条款块，
    **不能**据此断言“没有条款”，只能标记 NOT_STORED。

    除已校准的四类条款外，条款块还包含若干结构可读、语义未校准的列表：

    * ``extra_bonuses``：list4/list5，6 字节（tag + 金额 + 阈值）；
    * ``dated_bonus_terms``：list6，14 字节（含两个日期字段）；
    * ``extra_terms_31``：第 7 个计数列表，31 字节；
    * ``extended_terms``：条款块末尾的 u32 计数列表，每项 9 字节；
    * ``loan_future_terms``：租借行条款标志之前的 31 字节块（仅 kind=3）。

    这些字段只保存原始证据，**不**据此断言买断/工资承担等语义。
    """

    present: bool = False
    status: str = TERMS_NOT_STORED
    installments: tuple[tuple[int, int, int], ...] = ()  # (总额, 期数, 间隔月数)
    appearance_fees: tuple[tuple[int, int], ...] = ()  # (金额, 出场次数)
    international_appearance_fees: tuple[tuple[int, int], ...] = ()
    sell_on_profit_percent: int | None = None
    error: str | None = None
    extra_bonuses: tuple[RawExtraFee, ...] = ()
    dated_bonus_terms: tuple[str, ...] = ()
    extra_terms_31: tuple[str, ...] = ()
    extended_terms: tuple[str, ...] = ()
    loan_future_terms: tuple[str, ...] = ()
    monthly_fee_playing: int | None = None
    monthly_fee_unused: int | None = None
    parsed_lists: tuple[str, ...] = ()
    #: V6.5.1：条款块在**行内**的偏移与长度（字节，相对行起点）。
    #: ``block_offset=None`` 表示本行没有可定位的条款块；这不等于“没有条款”。
    block_offset: int | None = None
    block_length: int | None = None

    def clause_counts(self) -> dict[str, int]:
        return {
            CLAUSE_INSTALLMENT: len(self.installments),
            CLAUSE_APPEARANCE: len(self.appearance_fees),
            CLAUSE_INTERNATIONAL_APPEARANCE: len(self.international_appearance_fees),
            CLAUSE_SELL_ON_PROFIT: 1 if self.sell_on_profit_percent else 0,
            "EXTRA_BONUS": len(self.extra_bonuses),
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
    #: V6.5.1：原始行字节（无损）。不进入 to_dict，避免日志膨胀。
    row_bytes: bytes = b""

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
            "clause_block_offset": self.terms.block_offset,
            "clause_block_length": self.terms.block_length,
            "row_sha256": self.row_sha256,
            "fields_available": self.fields_available,
            "row_bytes_length": len(self.row_bytes),
        }


@dataclass
class RowWalk:
    """一次完整遍历的结果与统计。"""

    schema: int | None
    declared_rows: int
    bytes_total: int
    rows: list[RawTransferRow] = field(default_factory=list)
    empty_slots: int = 0
    #: 行边界可解析、但类型不是永久转会/租借（不进入账本）。
    non_transfer_rows: int = 0
    #: 行边界可解析、类型是转会但字段布局不可读（不猜测）。
    unreadable_transfer_rows: int = 0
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


def _extra_fee_items(body: bytes, list_key: str) -> tuple[RawExtraFee, ...]:
    items: list[RawExtraFee] = []
    for index in range(0, len(body) - _EXTRA_FEE_TERM.size + 1, _EXTRA_FEE_TERM.size):
        chunk = body[index : index + _EXTRA_FEE_TERM.size]
        tag, fee, threshold = _EXTRA_FEE_TERM.unpack(chunk)
        if tag != 2:
            continue
        items.append(
            RawExtraFee(
                list_key=list_key,
                tag=tag,
                fee=fee,
                threshold=threshold,
                raw_hex=chunk.hex(),
            )
        )
    return tuple(items)


def _row_terms(
    module,
    data: bytes,
    offset: int,
    end: int,
    kind: int,
    schema: int | None,
    fee: int | None,
) -> RawTerms:
    if kind not in (2, 3):
        return RawTerms()
    loan_future: tuple[str, ...] = ()
    playing: int | None = None
    unused: int | None = None
    try:
        if kind == 2:
            flag_at = module._transfer_terms_flag_at(data, offset, "transfer_man")
        else:
            # 租借行（kind=3）：条款标志之前有一个 31 字节项列表；
            # 布局与 fmsave._row_end 的 kind==3 分支一致（不做猜测）。
            pre_at = offset + 195
            if pre_at >= len(data):
                return RawTerms(
                    present=True, status=TERMS_PARTIAL, error="租借条款块偏移越界"
                )
            pre_count = data[pre_at]
            loan_future = tuple(
                data[pre_at + 1 + i * 31 : pre_at + 1 + (i + 1) * 31].hex()
                for i in range(pre_count)
            )
            extended_at = module._counted_items_end(data, pre_at, 31, "transfer_man")
            flag_at = module._extended_terms_end(data, extended_at, "transfer_man")
            if schema == 36:
                # fmsave 对 schema 36 把 fee 字段解释为“出场月费”，另有未出场月费字段。
                # 该语义来自 fmsave 的 loan_offers() 文档，尚未在游戏界面复核，
                # 因此写入条款时必须保持 PARTIALLY_VERIFIED。
                playing = fee if fee is not None and fee > 0 else None
                if offset + 174 + 4 <= len(data):
                    value = _U32.unpack_from(data, offset + 174)[0]
                    unused = value if value > 0 else None

        block_abs = pre_at if kind == 3 else flag_at
        has_block = bool(loan_future) or data[flag_at] != 0
        block_offset = (block_abs - offset) if has_block else None
        block_length = (end - block_abs) if has_block else None
        base = dict(
            loan_future_terms=loan_future,
            monthly_fee_playing=playing,
            monthly_fee_unused=unused,
            block_offset=block_offset,
            block_length=block_length,
        )
        if data[flag_at] == 0:
            return RawTerms(
                present=False,
                status=TERMS_NOT_STORED,
                parsed_lists=("loan_future_terms",) if loan_future else (),
                **base,
            )
        if not data.startswith(module._OPTIONAL_TERMS_TAG, flag_at):
            return RawTerms(
                present=True,
                status=TERMS_PARTIAL,
                error="条款标志不是 01 02",
                **base,
            )
        installments, appearance, international = module._bid_fees(
            data, flag_at, "transfer_man"
        )
        sell_on = module._next_sale_profit_percent(data, flag_at, end)

        cursor = flag_at + 2
        cursor = module._counted_items_end(data, cursor, 7, "transfer_man")
        cursor = module._counted_items_end(data, cursor, 6, "transfer_man")
        cursor = module._counted_items_end(data, cursor, 6, "transfer_man")
        cursor = module._counted_items_end(data, cursor, 6, "transfer_man")
        list4_count = data[cursor]
        list4 = data[cursor + 1 : cursor + 1 + list4_count * 6]
        cursor += 1 + list4_count * 6
        list5_count = data[cursor]
        list5 = data[cursor + 1 : cursor + 1 + list5_count * 6]
        cursor += 1 + list5_count * 6
        dated_count = data[cursor]
        dated = data[cursor + 1 : cursor + 1 + dated_count * 14]
        cursor += 1 + dated_count * 14
        extra31_count = data[cursor]
        extra31 = data[cursor + 1 : cursor + 1 + extra31_count * 31]
        cursor += 1 + extra31_count * 31
        extended_count = _U32.unpack_from(data, cursor)[0]
        extended_body = data[cursor + 4 : cursor + 4 + extended_count * 9]

        extras = _extra_fee_items(list4, "EXTRA_BONUS_1") + _extra_fee_items(
            list5, "EXTRA_BONUS_2"
        )
        dated_terms = tuple(
            dated[i : i + 14].hex() for i in range(0, len(dated), 14)
        )
        extra31_terms = tuple(
            extra31[i : i + 31].hex() for i in range(0, len(extra31), 31)
        )
        extended_terms = tuple(
            extended_body[i : i + 9].hex()
            for i in range(0, len(extended_body), 9)
        )
        parsed: list[str] = []
        for name, count in (
            ("installments", len(installments)),
            ("league_appearance", len(appearance)),
            ("international_appearance", len(international)),
            ("extra_bonus_1", len(extras)),
            ("dated_bonus_terms", len(dated_terms)),
            ("extra_terms_31", len(extra31_terms)),
            ("extended_terms", len(extended_terms)),
            ("sell_on_profit", 1 if sell_on else 0),
        ):
            if count:
                parsed.append(name)
        has_any = bool(
            installments
            or appearance
            or international
            or sell_on
            or extras
            or dated_terms
            or extra31_terms
            or extended_terms
            or loan_future
        )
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
            extra_bonuses=extras,
            dated_bonus_terms=dated_terms,
            extra_terms_31=extra31_terms,
            extended_terms=extended_terms,
            parsed_lists=tuple(parsed),
            **base,
        )
    except Exception as exc:  # noqa: BLE001 - 单行条款失败不能中断整体账本
        return RawTerms(
            present=True,
            status=TERMS_PARTIAL,
            error=f"{type(exc).__name__}: {exc}",
            loan_future_terms=loan_future,
            monthly_fee_playing=playing,
            monthly_fee_unused=unused,
        )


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
        if kind not in (2, 3):
            walk.non_transfer_rows += 1
        elif not fields_available:
            walk.unreadable_transfer_rows += 1
        person = buyer = seller = registration = fee = None
        status_code = None
        submitted_on = transfer_date = None
        terms = RawTerms()
        row_bytes = data[cursor:end]
        if fields_available:
            person, buyer, registration, fee = module._BID_FIELDS.unpack_from(
                data, cursor + module._PERSON_SELECTOR_AT
            )
            seller = _U32.unpack_from(data, cursor + module._SELLER_TEAM_AT)[0]
            status_code = data[cursor + module._STATUS_AT]
            submitted_on = _safe_date(module.decode_date(data, cursor + module._SUBMITTED_DATE_AT))
            transfer_date = _safe_date(module.decode_date(data, cursor + module._TRANSFER_DATE_AT))
            # V6.5.1：条款解析严格限制在本行字节内，避免读入下一行而伪造条款；
            # 这也保证“首次解析”与“从永久账本重新解析”结果一致。
            terms = _row_terms(module, row_bytes, 0, len(row_bytes), kind, schema, fee)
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
                row_sha256=hashlib.sha256(row_bytes).hexdigest(),
                fields_available=fields_available,
                row_bytes=row_bytes,
            )
        )
        cursor = end
    return walk


def iter_transfer_rows(data: bytes) -> Iterator[RawTransferRow]:
    """生成器版本（调用方自行处理错误）。"""

    yield from walk_transfer_rows(data).rows


def parse_row_bytes(row_bytes: bytes, schema: int | None) -> RawTransferRow:
    """从永久账本保存的**单行原始字节**重新解析（V6.5.1）。

    不依赖原始 FM27 存档：所有固定字段与条款块都在 ``row_bytes`` 内。
    解析失败会抛异常，由调用方记录为失败版本，绝不猜测。
    """

    if not row_bytes:
        raise ValueError("empty row bytes")
    module = _transfer_helpers()
    cursor = 0
    kind = row_bytes[cursor]
    fields_available = kind in (2, 3) and row_bytes.startswith(ROW_TAG, cursor + 1)
    person = buyer = seller = registration = fee = None
    status_code = None
    submitted_on = transfer_date = None
    terms = RawTerms()
    if fields_available:
        person, buyer, registration, fee = module._BID_FIELDS.unpack_from(
            row_bytes, cursor + module._PERSON_SELECTOR_AT
        )
        seller = _U32.unpack_from(row_bytes, cursor + module._SELLER_TEAM_AT)[0]
        status_code = row_bytes[cursor + module._STATUS_AT]
        submitted_on = _safe_date(
            module.decode_date(row_bytes, cursor + module._SUBMITTED_DATE_AT)
        )
        transfer_date = _safe_date(
            module.decode_date(row_bytes, cursor + module._TRANSFER_DATE_AT)
        )
        terms = _row_terms(module, row_bytes, cursor, len(row_bytes), kind, schema, fee)
    return RawTransferRow(
        ordinal=0,
        offset=0,
        end=len(row_bytes),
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
        row_sha256=hashlib.sha256(row_bytes).hexdigest(),
        fields_available=fields_available,
        row_bytes=row_bytes,
    )
