"""V6.5 终极转会取证：费用语义 + 未完成报价捕获 + 原始观测完整性。"""

from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FmSave, RawTransferObservation, Transfer
from app.services import raw_transfer_ledger as raw
from app.services.transfer_ledger.extractor import (
    FEE_STATE_KNOWN,
    FEE_STATE_NOT_APPLICABLE,
    FEE_STATE_UNKNOWN,
    FEE_STATE_UNRECORDED,
    LedgerRecord,
    ObservationRecord,
    _fee_state,
)
from app.services.transfer_ledger.repository import TransferLedgerRepository


def _row(*, kind: int, fee: int | None) -> SimpleNamespace:
    return SimpleNamespace(kind=kind, fee_raw=fee)


def test_fee_state_distinguishes_known_unrecorded_unknown() -> None:
    assert _fee_state(_row(kind=2, fee=12_000_000), seller_missing=False) == FEE_STATE_KNOWN
    # 无卖方且费用为 0：未记录，不能当成“免费转会”
    assert _fee_state(_row(kind=2, fee=0), seller_missing=True) == FEE_STATE_UNRECORDED
    # 有卖方但费用为 0：存档未给出成交价
    assert _fee_state(_row(kind=2, fee=0), seller_missing=False) == FEE_STATE_UNKNOWN
    # 租借：费用语义不适用
    assert _fee_state(_row(kind=3, fee=0), seller_missing=False) == FEE_STATE_NOT_APPLICABLE


def _record(**overrides) -> LedgerRecord:
    base = dict(
        source_record_id="tm-v65-1",
        ordinal=1,
        player_uid="9001",
        player_name="Fee Semantics Player",
        player_age=25,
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
        fee_raw=5_000_000,
        transfer_date=date(2027, 7, 1),
        submitted_on=None,
        terms_status="TERMS_NOT_STORED",
        fee_state=FEE_STATE_KNOWN,
        clauses=[],
        installments=[],
        raw_payload={"row_sha256": "abc"},
    )
    base.update(overrides)
    return LedgerRecord(**base)


def test_repository_persists_fee_state_and_keeps_unknown_null(
    db: Session, save: FmSave
) -> None:
    repo = TransferLedgerRepository(db)
    known, _ = repo.upsert_record(
        save.id,
        _record(source_record_id="tm-v65-known", fee_raw=5_000_000, fee_state=FEE_STATE_KNOWN),
        game_date=date(2027, 7, 1),
        schema=36,
    )
    unknown, _ = repo.upsert_record(
        save.id,
        _record(
            source_record_id="tm-v65-unknown",
            fee_raw=0,
            fee_state=FEE_STATE_UNKNOWN,
            transfer_type="FREE_UNVERIFIED",
            seller_team_id=0xFFFFFFFF,
            seller_club_uid=None,
            seller_club_name=None,
        ),
        game_date=date(2027, 7, 1),
        schema=36,
    )
    db.commit()

    assert known.base_fee == 5_000_000.0
    assert json.loads(known.raw_payload_json)["fee_state"] == FEE_STATE_KNOWN
    # 未知费用不得写 0
    assert unknown.base_fee is None
    assert json.loads(unknown.raw_payload_json)["fee_state"] == FEE_STATE_UNKNOWN
    stored = db.scalars(select(Transfer).where(Transfer.fm_save_id == save.id)).all()
    assert {row.source_record_id for row in stored} == {"tm-v65-known", "tm-v65-unknown"}


def test_raw_ledger_captures_negotiating_offers(db: Session, save: FmSave) -> None:
    """未完成报价也必须进入永久原始账本（先捕获、后清空）。"""
    offer = ObservationRecord(
        source_record_id="tm-offer-1",
        ordinal=7,
        transaction_status="negotiating",
        player_uid="9001",
        buyer_club_uid="111",
        seller_club_uid="222",
        transfer_type="PERMANENT",
        fee_raw=8_000_000,
        fee_state=FEE_STATE_KNOWN,
        verification="UNVERIFIED",
        raw_payload={"row_sha256": "def", "observation_only": True},
    )
    counts = raw.record_observations(db, save.id, [offer], save_scope_key="scope-v65")
    db.commit()

    assert counts.created == 1
    assert counts.status_counts.get(raw.STATUS_NEGOTIATING) == 1
    row = db.scalar(
        select(RawTransferObservation).where(RawTransferObservation.fm_save_id == save.id)
    )
    assert row is not None
    assert row.transfer_status == raw.STATUS_NEGOTIATING
    assert row.source_record_id == "tm-offer-1"
    payload = json.loads(row.raw_payload_json)
    assert payload["normalized"]["fee_raw"] == 8_000_000
    assert payload["raw_payload"]["observation_only"] is True


def test_map_status_recognises_lifecycle_words() -> None:
    assert raw.map_status("negotiating") == raw.STATUS_NEGOTIATING
    assert raw.map_status("agreed") == raw.STATUS_AGREED
    assert raw.map_status("cancelled") == raw.STATUS_CANCELLED
    assert raw.map_status("weird") == raw.STATUS_UNKNOWN
