"""V4.5.3-R1 账本/条款/覆盖率/AI 学习污染测试（无真实存档依赖）。"""

from __future__ import annotations

import struct
from dataclasses import replace
from datetime import date

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Club,
    PlayerInstance,
    Transfer,
    TransferClause,
    TransferPaymentInstallment,
)
from app.services.fm27_transfer_forensics.constants import (
    CLAUSE_APPEARANCE,
    CLAUSE_INSTALLMENT,
    CLAUSE_SELL_ON_PROFIT,
    SUPPORTED_SECTION_SCHEMAS,
    TERMS_CONFIRMED_NONE,
    TERMS_NOT_STORED,
    TERMS_READ_COMPLETE,
    status_semantics,
)
from app.services.fm27_transfer_forensics.schema_registry import (
    SchemaGateError,
    resolve_profile,
)
from app.services.fm27_transfer_forensics.transfer_clause_discovery import (
    discover_clauses,
    expand_installments,
)
from app.services.fm27_transfer_forensics.transfer_record_discovery import (
    RawTerms,
    RawTransferRow,
    walk_transfer_rows,
)
from app.services.transfer_ledger.constants import (
    PARTIALLY_VERIFIED,
    STATUS_COMPLETED,
    STATUS_PENDING,
    TRANSFER_FREE_UNVERIFIED,
    TRANSFER_LOAN,
    TRANSFER_PERMANENT,
    UNVERIFIED,
    VERIFIED,
)
from app.services.transfer_ledger.coverage import SelectedLeagueTransferCoverageAuditor
from app.services.transfer_ledger.evidence_validator import TransferEvidenceValidator
from app.services.transfer_ledger.extractor import ExtractionResult, LedgerRecord
from app.services.transfer_ledger.repository import TransferLedgerRepository


def test_supported_schemas_are_explicit() -> None:
    assert SUPPORTED_SECTION_SCHEMAS == {35, 36}


def test_schema_gate_accepts_verified_profile() -> None:
    profile = resolve_profile("27.1.0+2505117", 36)
    assert profile.verification == "VERIFIED_BY_LOCAL_EVIDENCE"
    assert profile.section_schema == 36


@pytest.mark.parametrize("schema", [34, 37, 99])
def test_schema_gate_rejects_unknown_schema(schema: int) -> None:
    with pytest.raises(SchemaGateError):
        resolve_profile("27.1.0+2505117", schema)


def test_schema_gate_rejects_unknown_build() -> None:
    with pytest.raises(SchemaGateError):
        resolve_profile("28.0.0+1", 36)


def test_status_semantics_never_upgrade_unverified() -> None:
    assert status_semantics(20).status == "COMPLETED"
    assert status_semantics(20).verification == "VERIFIED"
    assert status_semantics(15).verification == "PARTIALLY_VERIFIED"
    assert status_semantics(12345).status == "UNKNOWN"
    assert status_semantics(12345).verification == "UNVERIFIED"


def _section(rows: list[bytes]) -> bytes:
    body = b"".join(rows)
    header = b"\x03\x01tad." + struct.pack("<H", 36) + b"\x00"
    header += struct.pack("<I", len(rows))
    return header + body


def test_walker_handles_empty_slots_and_unknown_kind() -> None:
    pytest.importorskip(
        "fmsave.readers.transfer_offers", reason="fmsave 为可选依赖（本次 CI 不安装）"
    )
    row = b"\x04\x14\x00" + b"\x00" * 115  # kind=4 固定 118 字节
    data = _section([b"\x00", row, row])
    walk = walk_transfer_rows(data)
    assert walk.declared_rows == 3
    assert walk.empty_slots == 1
    assert walk.parsed_rows == 2
    assert walk.kind_counts() == {4: 2}
    # 非 2/3 行不读取语义字段，避免误读
    assert all(not item.fields_available for item in walk.rows)


def _row(terms: RawTerms) -> RawTransferRow:
    return RawTransferRow(
        ordinal=0,
        offset=0,
        end=10,
        kind=2,
        status_code=20,
        person_selector=100,
        buyer_team_id=20,
        seller_team_id=10,
        registration_team_id=20,
        fee_raw=1_000_000,
        submitted_on=date(2027, 7, 1),
        transfer_date=date(2027, 7, 15),
        terms=terms,
        row_sha256="deadbeef",
        fields_available=True,
    )


def test_discover_clauses_and_expand_installments() -> None:
    terms = RawTerms(
        present=True,
        status=TERMS_READ_COMPLETE,
        installments=((3_000_000, 3, 12),),
        appearance_fees=((500_000, 20),),
        international_appearance_fees=(),
        sell_on_profit_percent=15,
    )
    clauses = discover_clauses(_row(terms), "tm-test")
    types = {clause.clause_type for clause in clauses}
    assert types == {CLAUSE_INSTALLMENT, CLAUSE_APPEARANCE, CLAUSE_SELL_ON_PROFIT}
    installment = next(c for c in clauses if c.clause_type == CLAUSE_INSTALLMENT)
    expanded = expand_installments(
        replace(installment), transfer_date=None, source_record_id="tm-test"
    )
    assert len(expanded) == 3
    assert all(item["amount"] is None for item in expanded)
    assert all(item["due_date"] is None for item in expanded)
    assert all(item["schedule_basis"] == "UNVERIFIED_SEMANTICS" for item in expanded)


def test_discover_clauses_absent_terms_is_not_confirmed_none() -> None:
    assert discover_clauses(_row(RawTerms()), "tm-test") == []
    assert RawTerms().status == TERMS_NOT_STORED


def test_evidence_validator_blocks_partial_and_pending() -> None:
    validator = TransferEvidenceValidator()
    verified = LedgerRecord(
        source_record_id="a",
        ordinal=1,
        player_uid="1",
        player_name="A",
        player_age=22,
        buyer_team_id=20,
        buyer_club_uid="20",
        buyer_club_name="B",
        buyer_nation_id=1,
        seller_team_id=10,
        seller_club_uid="10",
        seller_club_name="S",
        seller_nation_id=1,
        record_kind=2,
        raw_status_code=20,
        transfer_type=TRANSFER_PERMANENT,
        transaction_status=STATUS_COMPLETED,
        verification=VERIFIED,
        verification_reasons=[],
        fee_raw=100,
        transfer_date=date(2027, 7, 1),
        submitted_on=None,
        terms_status=TERMS_READ_COMPLETE,
    )
    assert validator.validate(verified).learning_eligible is True

    partial = LedgerRecord(**{**verified.__dict__, "verification": PARTIALLY_VERIFIED})
    assert validator.validate(partial).learning_eligible is False

    pending = LedgerRecord(
        **{**verified.__dict__, "transaction_status": STATUS_PENDING, "verification": PARTIALLY_VERIFIED}
    )
    assert validator.validate(pending).learning_eligible is False

    unverified = LedgerRecord(**{**verified.__dict__, "verification": UNVERIFIED})
    assert validator.validate(unverified).learning_eligible is False


def _result(records: list[LedgerRecord], states: dict[str, int]) -> ExtractionResult:
    return ExtractionResult(
        build="27.1.0+2505117",
        game_date=date(2027, 8, 24),
        schema=36,
        gate_state="OPEN",
        gate_reason=None,
        rows_total=100,
        parsed_rows=100,
        empty_slots=0,
        kind_counts={2: 100},
        status_counts={20: 90, 15: 10},
        records=records,
        skipped_by_status={15: 10},
        clause_state_counts=states,
    )


def test_coverage_keeps_unconfirmed_clauses_separate() -> None:
    record = LedgerRecord(
        source_record_id="a",
        ordinal=1,
        player_uid="1",
        player_name="A",
        player_age=22,
        buyer_team_id=20,
        buyer_club_uid="20",
        buyer_club_name="B",
        buyer_nation_id=1,
        seller_team_id=10,
        seller_club_uid="10",
        seller_club_name="S",
        seller_nation_id=1,
        record_kind=2,
        raw_status_code=20,
        transfer_type=TRANSFER_PERMANENT,
        transaction_status=STATUS_COMPLETED,
        verification=VERIFIED,
        verification_reasons=[],
        fee_raw=100,
        transfer_date=date(2027, 7, 1),
        submitted_on=None,
        terms_status=TERMS_NOT_STORED,
    )
    coverage = SelectedLeagueTransferCoverageAuditor().audit(
        _result([record], {TERMS_NOT_STORED: 1, TERMS_CONFIRMED_NONE: 0})
    )
    completeness = coverage["completeness"]
    assert completeness["clause_unconfirmed_transactions"] == 1
    assert completeness["clause_confirmed_none_transactions"] == 0
    assert completeness["clause_complete_ratio_of_readable"] is None
    assert coverage["transfers"]["verified"] == 1


def test_repository_is_idempotent(db: Session, save) -> None:
    repository = TransferLedgerRepository(db)
    record = LedgerRecord(
        source_record_id="tm-idem",
        ordinal=1,
        player_uid="1001",
        player_name="模拟球员",
        player_age=24,
        buyer_team_id=20,
        buyer_club_uid="2001",
        buyer_club_name="买方",
        buyer_nation_id=1,
        seller_team_id=10,
        seller_club_uid="1001",
        seller_club_name="卖方",
        seller_nation_id=1,
        record_kind=2,
        raw_status_code=20,
        transfer_type=TRANSFER_PERMANENT,
        transaction_status=STATUS_COMPLETED,
        verification=VERIFIED,
        verification_reasons=[],
        fee_raw=2_000_000,
        transfer_date=date(2027, 7, 1),
        submitted_on=None,
        terms_status=TERMS_READ_COMPLETE,
        clauses=[],
        installments=[],
    )
    first, created = repository.upsert_record(save.id, record, game_date=date(2027, 8, 1), schema=36)
    second, created_again = repository.upsert_record(
        save.id, record, game_date=date(2027, 8, 1), schema=36
    )
    db.commit()
    assert created is True
    assert created_again is False
    assert first.id == second.id
    assert db.scalar(select(func.count(Transfer.id))) == 1
    assert db.scalar(select(func.count(TransferClause.id))) == 0
    assert db.scalar(select(func.count(TransferPaymentInstallment.id))) == 0


def test_loan_records_never_enter_fact_price_stats() -> None:
    record = LedgerRecord(
        source_record_id="loan-1",
        ordinal=1,
        player_uid="1",
        player_name="A",
        player_age=22,
        buyer_team_id=20,
        buyer_club_uid="20",
        buyer_club_name="B",
        buyer_nation_id=1,
        seller_team_id=10,
        seller_club_uid="10",
        seller_club_name="S",
        seller_nation_id=1,
        record_kind=3,
        raw_status_code=20,
        transfer_type=TRANSFER_LOAN,
        transaction_status=STATUS_COMPLETED,
        verification=PARTIALLY_VERIFIED,
        verification_reasons=["状态 19：未来/待生效交易，未完成"],
        fee_raw=None,
        transfer_date=date(2027, 7, 1),
        submitted_on=None,
        terms_status="INACCESSIBLE",
    )
    assert record.learning_eligible is False


def _identity_record(**overrides: object) -> LedgerRecord:
    base: dict[str, object] = dict(
        source_record_id="tm-club-1",
        ordinal=1,
        player_uid="1001",
        player_name="身份球员",
        player_age=24,
        buyer_team_id=20,
        buyer_club_uid="2001",
        buyer_club_name="买方",
        buyer_nation_id=1,
        seller_team_id=10,
        seller_club_uid="1001",
        seller_club_name="卖方",
        seller_nation_id=1,
        record_kind=2,
        raw_status_code=20,
        transfer_type=TRANSFER_PERMANENT,
        transaction_status=STATUS_COMPLETED,
        verification=VERIFIED,
        verification_reasons=[],
        fee_raw=2_000_000,
        transfer_date=date(2027, 7, 1),
        submitted_on=None,
        terms_status=TERMS_READ_COMPLETE,
    )
    base.update(overrides)
    return LedgerRecord(**base)  # type: ignore[arg-type]


def _instance_for(db: Session, save, uid: str = "1001") -> PlayerInstance:
    instance = db.scalar(
        select(PlayerInstance).where(
            PlayerInstance.fm_save_id == save.id, PlayerInstance.save_local_uid == uid
        )
    )
    assert instance is not None
    return instance


def test_permanent_transfer_binds_player_current_club_from_save_field(db: Session, save) -> None:
    repository = TransferLedgerRepository(db)
    record = _identity_record(player_current_club_uid="2001", player_current_club_name="买方")
    transfer, _ = repository.upsert_record(save.id, record, game_date=date(2027, 8, 1), schema=36)
    db.commit()

    instance = _instance_for(db, save)
    buyer = db.scalar(select(Club).where(Club.fm_save_id == save.id, Club.uid == "2001"))
    seller = db.scalar(select(Club).where(Club.fm_save_id == save.id, Club.uid == "1001"))
    assert buyer is not None and seller is not None
    assert instance.club_id == buyer.id
    assert instance.club_link_source == "player_club_field"
    assert instance.club_linked_at is not None
    assert transfer.from_club_id == seller.id
    assert transfer.to_club_id == buyer.id
    assert repository.identity_club_bound_count == 1


def test_current_club_never_guessed_from_buyer_or_seller(db: Session, save) -> None:
    repository = TransferLedgerRepository(db)
    # 球员在历史交易之后又转会，存档当前俱乐部既不是买方也不是卖方。
    record = _identity_record(player_current_club_uid="3001", player_current_club_name="现俱乐部")
    repository.upsert_record(save.id, record, game_date=date(2027, 8, 1), schema=36)
    db.commit()

    instance = _instance_for(db, save)
    current = db.scalar(select(Club).where(Club.fm_save_id == save.id, Club.uid == "3001"))
    buyer = db.scalar(select(Club).where(Club.fm_save_id == save.id, Club.uid == "2001"))
    assert current is not None and buyer is not None
    assert instance.club_id == current.id
    assert instance.club_id != buyer.id


def test_missing_current_club_keeps_null_and_does_not_overwrite_verified_link(db: Session, save) -> None:
    repository = TransferLedgerRepository(db)
    repository.upsert_record(
        save.id,
        _identity_record(source_record_id="tm-a", player_current_club_uid=None),
        game_date=date(2027, 8, 1),
        schema=36,
    )
    db.commit()
    instance = _instance_for(db, save)
    assert instance.club_id is None

    # 先绑定一个本存档内已验证俱乐部，再用不同当前俱乐部的记录同步：不得覆盖。
    seller = db.scalar(select(Club).where(Club.fm_save_id == save.id, Club.uid == "1001"))
    assert seller is not None
    instance.club_id = seller.id
    instance.club_link_source = "snapshot_backfill"
    db.commit()

    repository.upsert_record(
        save.id,
        _identity_record(
            source_record_id="tm-b",
            player_current_club_uid="2001",
            player_current_club_name="买方",
        ),
        game_date=date(2027, 8, 1),
        schema=36,
    )
    db.commit()
    refreshed = _instance_for(db, save)
    assert refreshed.club_id == seller.id
    assert refreshed.club_link_source == "snapshot_backfill"


def test_loan_and_free_transfers_share_verified_club_binding(db: Session, save) -> None:
    repository = TransferLedgerRepository(db)
    repository.upsert_record(
        save.id,
        _identity_record(
            source_record_id="tm-loan",
            player_uid="2002",
            player_name="租借球员",
            record_kind=3,
            transfer_type=TRANSFER_LOAN,
            fee_raw=None,
            player_current_club_uid="2001",
            player_current_club_name="买方",
        ),
        game_date=date(2027, 8, 1),
        schema=36,
    )
    repository.upsert_record(
        save.id,
        _identity_record(
            source_record_id="tm-free",
            player_uid="2003",
            player_name="自由球员",
            seller_team_id=0,
            seller_club_uid=None,
            seller_club_name=None,
            transfer_type=TRANSFER_FREE_UNVERIFIED,
            fee_raw=0,
            player_current_club_uid="2001",
            player_current_club_name="买方",
        ),
        game_date=date(2027, 8, 1),
        schema=36,
    )
    db.commit()

    buyer = db.scalar(select(Club).where(Club.fm_save_id == save.id, Club.uid == "2001"))
    assert buyer is not None
    for uid, record_id in (("2002", "tm-loan"), ("2003", "tm-free")):
        instance = _instance_for(db, save, uid)
        assert instance.club_id == buyer.id
        transfer = db.scalar(
            select(Transfer).where(
                Transfer.fm_save_id == save.id, Transfer.source_record_id == record_id
            )
        )
        assert transfer is not None
        assert transfer.player_instance_id == instance.id
        assert transfer.to_club_id == buyer.id
    # 自由转会没有可验证卖方，from_club 必须保持 NULL，而不是猜一个俱乐部。
    free = db.scalar(
        select(Transfer).where(
            Transfer.fm_save_id == save.id, Transfer.source_record_id == "tm-free"
        )
    )
    assert free is not None and free.from_club_id is None
