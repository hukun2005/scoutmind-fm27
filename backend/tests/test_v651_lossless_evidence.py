"""V6.5.1 无损原始证据 + 永久重新解析测试。

真实存档相关用例在存档不存在时自动 skip；不伪造存档。
"""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import date, datetime
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FmSave, RawTransferObservation, TransferReprocessRun
from app.services import raw_transfer_ledger as raw
from app.services.fm27_transfer_forensics.save_section_scanner import (
    read_section,
    section_schema,
)
from app.services.fm27_transfer_forensics.transfer_record_discovery import walk_transfer_rows
from app.services.transfer_ledger.extractor import (
    FEE_STATE_KNOWN,
    ObservationRecord,
    _clauses_for_row,
    _fee_state,
)
from app.services.transfer_ledger.reprocess import reprocess_transfer_observations

BRIGHTON = Path(
    r"C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-布莱顿.fm"
)


def _load_sample_row():
    if not BRIGHTON.exists():
        pytest.skip("真实存档不存在，跳过真实行无损测试")
    data = read_section(BRIGHTON, "transfer_man")
    schema = section_schema(data)
    walk = walk_transfer_rows(data)
    for row in walk.rows:
        if row.kind == 2 and row.fields_available and row.fee_raw and row.terms.present:
            return schema, row
    for row in walk.rows:
        if row.kind == 2 and row.fields_available:
            return schema, row
    pytest.skip("真实存档没有可用的 kind=2 行")


def test_raw_observation_stores_lossless_row_bytes(db: Session, save: FmSave) -> None:
    schema, row = _load_sample_row()
    source_id = "tm-v651-lossless-1"
    terms_status, clauses, installments = _clauses_for_row(row, source_id)
    record = ObservationRecord(
        source_record_id=source_id,
        ordinal=row.ordinal,
        transaction_status="completed",
        player_uid="9001",
        buyer_club_uid="111",
        seller_club_uid="222",
        transfer_type="PERMANENT",
        fee_raw=row.fee_raw,
        fee_state=_fee_state(row, seller_missing=False),
        verification="VERIFIED",
        raw_payload={"row_sha256": row.row_sha256, "observation_only": True},
        terms_status=terms_status,
        clauses=tuple(clauses),
        installments=tuple(installments),
        row_offset=row.offset,
        row_length=row.row_size,
        row_bytes=row.row_bytes,
        row_schema=schema,
        clause_block_offset=row.terms.block_offset,
        clause_block_length=row.terms.block_length,
    )
    counts = raw.record_observations(db, save.id, [record], save_scope_key="v651")
    db.commit()
    assert counts.created == 1

    stored = db.scalar(
        select(RawTransferObservation).where(
            RawTransferObservation.fm_save_id == save.id,
            RawTransferObservation.source_record_id == source_id,
        )
    )
    assert stored is not None
    restored = base64.b64decode(stored.row_bytes_b64 or "", validate=True)
    assert restored == row.row_bytes
    assert hashlib.sha256(restored).hexdigest() == row.row_sha256
    assert stored.row_offset == row.offset
    assert stored.row_length == row.row_size
    assert stored.row_schema == schema
    if row.terms.block_offset is not None and row.terms.block_length:
        block = base64.b64decode(stored.clause_block_b64 or "", validate=True)
        assert block == row.row_bytes[
            row.terms.block_offset : row.terms.block_offset + row.terms.block_length
        ]
        assert stored.clause_block_hash == hashlib.sha256(block).hexdigest()


def test_reprocess_reads_only_permanent_ledger(db: Session, save: FmSave) -> None:
    """重新解析只依赖数据库中的原始行字节，不接收任何存档路径。"""
    schema, row = _load_sample_row()
    source_id = "tm-v651-reprocess-1"
    terms_status, clauses, installments = _clauses_for_row(row, source_id)
    raw.record_observations(
        db,
        save.id,
        [
            ObservationRecord(
                source_record_id=source_id,
                ordinal=row.ordinal,
                transaction_status="completed",
                player_uid="9001",
                buyer_club_uid="111",
                seller_club_uid="222",
                transfer_type="PERMANENT",
                fee_raw=row.fee_raw,
                fee_state=_fee_state(row, seller_missing=False),
                verification="VERIFIED",
                raw_payload={"row_sha256": row.row_sha256, "observation_only": True},
                terms_status=terms_status,
                clauses=tuple(clauses),
                installments=tuple(installments),
                row_offset=row.offset,
                row_length=row.row_size,
                row_bytes=row.row_bytes,
                row_schema=schema,
                clause_block_offset=row.terms.block_offset,
                clause_block_length=row.terms.block_length,
            )
        ],
        save_scope_key="v651",
    )
    db.commit()

    result = reprocess_transfer_observations(db, save.id)
    db.commit()

    assert result["total"] == 1
    assert result["success"] == 1
    assert result["failed"] == 0
    runs = db.scalars(
        select(TransferReprocessRun).where(TransferReprocessRun.fm_save_id == save.id)
    ).all()
    assert len(runs) == 1
    assert runs[0].status == "SUCCESS"
    assert runs[0].parser_version == "v6.5.1"
    observation = db.scalar(
        select(RawTransferObservation).where(
            RawTransferObservation.fm_save_id == save.id,
            RawTransferObservation.source_record_id == source_id,
        )
    )
    assert observation.reprocess_count == 1
    assert observation.last_reprocess_status == "SUCCESS"
    # 原始证据没有被覆盖
    assert base64.b64decode(observation.row_bytes_b64 or "") == row.row_bytes


def test_reprocess_records_failure_without_overwriting_evidence(
    db: Session, save: FmSave
) -> None:
    observation = RawTransferObservation(
        fm_save_id=save.id,
        observation_key="tampered-key",
        source_type="fm27_transfer_man",
        source_record_id="tm-tampered",
        raw_payload_json=json.dumps(
            {"normalized": {"row_sha256": "0" * 64, "fee_raw": 1}}
        ),
        observed_at=datetime(2026, 7, 1),
        transfer_status="COMPLETED",
        verification_status="UNVERIFIED",
        row_bytes_b64=base64.b64encode(b"\x02tad.tampered").decode("ascii"),
        row_schema=36,
    )
    db.add(observation)
    db.commit()

    result = reprocess_transfer_observations(db, save.id)
    db.commit()
    assert result["failed"] == 1
    run = db.scalar(
        select(TransferReprocessRun).where(TransferReprocessRun.fm_save_id == save.id)
    )
    assert run.status == "FAILED"
    assert "hash mismatch" in (run.error or "")
