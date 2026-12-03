"""V4.5.6 租借条款与未校准条款列表的真实结构测试。

测试使用与真实存档一致的字节布局（不访问真实存档），验证：

* 租借行（kind=3）条款块可解析，不再统一 INACCESSIBLE；
* list4/list5 奖励项以 UNVERIFIED 进入条款，不冒充已确认语义；
* schema 36 的出场/未出场月费按 PARTIALLY_VERIFIED 保存；
* 未解析的 31 字节租借条款块保留为原始证据，不生成虚构条款。
"""

from __future__ import annotations

import importlib
import struct
from dataclasses import replace
from datetime import date

import pytest

from app.services.fm27_transfer_forensics.constants import (
    CLAUSE_APPEARANCE,
    CLAUSE_EXTRA_BONUS,
    CLAUSE_INSTALLMENT,
    CLAUSE_LOAN_MONTHLY_FEE,
    TERMS_NOT_STORED,
    TERMS_READ_COMPLETE,
)
from app.services.fm27_transfer_forensics.transfer_clause_discovery import discover_clauses
from app.services.fm27_transfer_forensics.transfer_record_discovery import (
    RawExtraFee,
    RawTerms,
    RawTransferRow,
    _row_terms,
)


def _loan_row(terms: RawTerms) -> RawTransferRow:
    return RawTransferRow(
        ordinal=0,
        offset=0,
        end=300,
        kind=3,
        status_code=20,
        person_selector=100,
        buyer_team_id=20,
        seller_team_id=10,
        registration_team_id=20,
        fee_raw=0,
        submitted_on=date(2027, 7, 1),
        transfer_date=date(2027, 7, 15),
        terms=terms,
        row_sha256="deadbeef",
        fields_available=True,
    )


def test_loan_clauses_are_structured_and_marked() -> None:
    terms = RawTerms(
        present=True,
        status=TERMS_READ_COMPLETE,
        installments=((1_200_000, 2, 6),),
        appearance_fees=((50_000, 20),),
        extra_bonuses=(
            RawExtraFee("EXTRA_BONUS_1", 2, 10_000, 10, "02a0860100 0a".replace(" ", "")),
        ),
        monthly_fee_playing=5_000,
        monthly_fee_unused=1_200,
    )
    clauses = discover_clauses(_loan_row(terms), "tm-loan")
    types = {clause.clause_type for clause in clauses}
    assert types == {
        CLAUSE_INSTALLMENT,
        CLAUSE_APPEARANCE,
        CLAUSE_EXTRA_BONUS,
        CLAUSE_LOAN_MONTHLY_FEE,
    }
    installments = [c for c in clauses if c.clause_type == CLAUSE_INSTALLMENT]
    assert installments[0].trigger_condition.startswith("租借费分 2 期")
    appearance = next(c for c in clauses if c.clause_type == CLAUSE_APPEARANCE)
    assert "租借期间联赛出场" in (appearance.trigger_condition or "")
    extra = next(c for c in clauses if c.clause_type == CLAUSE_EXTRA_BONUS)
    assert extra.verification_status == "UNVERIFIED"
    monthly = [c for c in clauses if c.clause_type == CLAUSE_LOAN_MONTHLY_FEE]
    assert {c.verification_status for c in monthly} == {"PARTIALLY_VERIFIED"}
    assert {c.amount for c in monthly} == {5_000.0, 1_200.0}


def _module():
    pytest.importorskip("fmsave.readers.transfer_offers", reason="fmsave 可选依赖")
    return importlib.import_module("fmsave.readers.transfer_offers")


def _loan_buffer(
    module,
    *,
    pre_terms: bytes = b"",
    appearance: tuple[int, int] | None = None,
    has_terms: bool = True,
) -> tuple[bytes, int, int]:
    data = bytearray(400)
    # 租借月费字段（schema 36）：出场 700，未出场 200
    struct.pack_into("<I", data, 174, 200)
    pre_at = 195
    data[pre_at] = 1 if pre_terms else 0
    cursor = pre_at + 1
    if pre_terms:
        data[cursor : cursor + len(pre_terms)] = pre_terms
        cursor += len(pre_terms)
    # 扩展 31 字节列表（空）
    struct.pack_into("<I", data, cursor, 0)
    flag_at = cursor + 4
    if not has_terms:
        data[flag_at] = 0
        return bytes(data), flag_at, 700
    data[flag_at : flag_at + 2] = module._OPTIONAL_TERMS_TAG
    p = flag_at + 2
    # installments
    data[p] = 0
    p += 1
    # league appearances
    if appearance is None:
        data[p] = 0
        p += 1
    else:
        data[p] = 1
        p += 1
        struct.pack_into("<BIB", data, p, 2, appearance[0], appearance[1])
        p += 6
    # intl appearances + list4 + list5 + list6 + list7
    for _ in range(5):
        data[p] = 0
        p += 1
    # extended terms（u32 计数）
    struct.pack_into("<I", data, p, 0)
    return bytes(data), flag_at, 700


def test_row_terms_parses_loan_block_and_monthly_fees() -> None:
    module = _module()
    data, flag_at, playing = _loan_buffer(module, appearance=(60_000, 25))
    terms = _row_terms(module, data, 0, 400, 3, 36, playing)
    assert terms.present is True
    assert terms.status == TERMS_READ_COMPLETE
    assert terms.appearance_fees == ((60_000, 25),)
    assert terms.monthly_fee_playing == 700
    assert terms.monthly_fee_unused == 200


def test_row_terms_keeps_unparsed_loan_future_block_as_evidence() -> None:
    module = _module()
    block = bytes(range(31))
    data, flag_at, playing = _loan_buffer(
        module, pre_terms=block, has_terms=False
    )
    terms = _row_terms(module, data, 0, 400, 3, 36, playing)
    assert terms.present is False
    assert terms.status == TERMS_NOT_STORED
    assert terms.loan_future_terms == (block.hex(),)
    assert "loan_future_terms" in terms.parsed_lists
    # 未解析块不得生成任何条款
    assert discover_clauses(_loan_row(replace(terms)), "tm-loan") == []
