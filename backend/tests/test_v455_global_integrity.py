"""V4.5.5 全球转会数据完整性：账本更新、币种保留、同名存档隔离。"""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import FmSave, PassiveSyncState, Transfer
from app.services.passive_transfer.engine import ensure_save_for_scope
from app.services.transfer_ledger.extractor import ExtractionResult, LedgerRecord
from app.services.transfer_ledger.repository import TransferLedgerRepository
from app.services.transfer_ledger.sync import TransferIncrementalSyncEngine


def _record(**overrides) -> LedgerRecord:
    base = dict(
        source_record_id="tm-stable-1",
        ordinal=1,
        player_uid="1001",
        player_name="Stable Player",
        player_age=24,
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
        fee_raw=1_000_000,
        transfer_date=date(2026, 7, 1),
        submitted_on=date(2026, 6, 28),
        terms_status="TERMS_NOT_STORED",
        clauses=[],
        installments=[],
        raw_payload={"test": True},
    )
    base.update(overrides)
    return LedgerRecord(**base)


def _state(db: Session, scope: str) -> PassiveSyncState:
    row = PassiveSyncState(
        save_scope_key=scope,
        file_key=f"fk:{scope}",
        identity_status="VERIFIED",
        phase="MONITORING",
        enabled=True,
        checkpoint_json="{}",
        metrics_json="{}",
        notes_json="[]",
    )
    db.add(row)
    db.flush()
    return row


def test_ledger_status_transition_updates_same_row(db: Session, save: FmSave) -> None:
    repo = TransferLedgerRepository(db)
    pending, created = repo.upsert_record(
        save.id,
        _record(transaction_status="pending", raw_status_code=19, fee_raw=900_000),
        game_date=date(2026, 6, 29),
        schema=36,
    )
    db.commit()
    transfer_id = pending.id
    assert created is True

    done, created_again = repo.upsert_record(
        save.id,
        _record(transaction_status="completed", raw_status_code=20, fee_raw=1_200_000),
        game_date=date(2026, 7, 2),
        schema=36,
    )
    db.commit()

    assert created_again is False
    assert done.id == transfer_id
    assert done.status == "completed"
    assert done.base_fee == 1_200_000
    assert db.scalar(select(func.count()).select_from(Transfer)) == 1


def test_rescan_does_not_clear_verified_currency(db: Session, save: FmSave) -> None:
    repo = TransferLedgerRepository(db)
    transfer, _ = repo.upsert_record(save.id, _record(), game_date=date(2026, 7, 2), schema=36)
    transfer.currency = "GBP"
    db.commit()

    rescanned, created = repo.upsert_record(
        save.id, _record(fee_raw=1_000_000), game_date=date(2026, 7, 2), schema=36
    )
    db.commit()

    assert created is False
    assert rescanned.id == transfer.id
    assert rescanned.currency == "GBP"


def test_same_filename_different_scope_is_isolated(db: Session) -> None:
    state_a = _state(db, "sb:v1:aaaaaaaaaaaaaaaa")
    save_a = ensure_save_for_scope(
        db, name="同名存档", scope_key=state_a.save_scope_key, game_build="27.1.0+1"
    )
    state_a.fm_save_id = save_a.id
    db.commit()

    state_b = _state(db, "sb:v1:bbbbbbbbbbbbbbbb")
    save_b = ensure_save_for_scope(
        db, name="同名存档", scope_key=state_b.save_scope_key, game_build="27.1.0+1"
    )
    state_b.fm_save_id = save_b.id
    db.commit()

    assert save_a.id != save_b.id
    assert save_b.name != save_a.name
    assert save_b.name.startswith("同名存档 #")
    # 同一作用域重新解析必须稳定，不因名称变化新建存档。
    again = ensure_save_for_scope(
        db, name="被重命名", scope_key=state_b.save_scope_key, game_build="27.1.0+1"
    )
    assert again.id == save_b.id


def test_batch_identity_collision_is_disambiguated(db: Session, save: FmSave) -> None:
    """两笔不同原始行生成相同 ID 时，必须拆成两条，不能静默覆盖。"""
    first = _record(source_record_id="tm-collision", raw_payload={"row_sha256": "a" * 64})
    second = _record(
        source_record_id="tm-collision",
        player_name="Collision Player",
        raw_payload={"row_sha256": "b" * 64},
    )
    result = ExtractionResult(
        build="27.1.0+1",
        game_date=date(2026, 7, 2),
        schema=36,
        gate_state="OPEN",
        gate_reason=None,
        rows_total=2,
        parsed_rows=2,
        empty_slots=0,
        kind_counts={2: 2},
        status_counts={20: 2},
        records=[first, second],
        skipped_by_status={},
        clause_state_counts={},
    )
    counts = TransferIncrementalSyncEngine(db).apply(
        save.id, result, game_date=date(2026, 7, 2), schema=36
    )
    db.commit()

    assert counts["identity_collisions"] == 1
    assert counts["created"] == 2
    ids = set(db.scalars(select(Transfer.source_record_id)))
    assert "tm-collision" in ids
    assert len(ids) == 2


def test_same_scope_same_name_reuses_save(db: Session) -> None:
    state = _state(db, "sb:v1:cccccccccccccccc")
    first = ensure_save_for_scope(
        db, name="唯一存档", scope_key=state.save_scope_key, game_build=None
    )
    state.fm_save_id = first.id
    db.commit()
    second = ensure_save_for_scope(
        db, name="唯一存档", scope_key=state.save_scope_key, game_build="27.1.0+2"
    )
    db.commit()
    assert second.id == first.id
    assert second.game_build == "27.1.0+2"
