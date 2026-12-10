"""V4.5.5 全球转会数据完整性：账本更新、币种保留、同名存档隔离。"""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    ClubTransferProfile,
    ClubTransferRelationship,
    FmSave,
    PassiveSyncState,
    Player,
    PlayerInstance,
    Transfer,
    TransferLearningEvent,
)
from app.services import transfer_learning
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


def _extraction(*records: LedgerRecord) -> ExtractionResult:
    return ExtractionResult(
        build="27.1.0+1",
        game_date=date(2026, 7, 2),
        schema=36,
        gate_state="OPEN",
        gate_reason=None,
        rows_total=len(records),
        parsed_rows=len(records),
        empty_slots=0,
        kind_counts={2: len(records)},
        status_counts={20: len(records)},
        records=list(records),
        skipped_by_status={},
        clause_state_counts={},
    )


def test_ledger_registers_player_identity_idempotently(db: Session, save: FmSave) -> None:
    """账本交易按 player_uid 登记 PlayerInstance；重复扫描不新建身份。"""
    repo = TransferLedgerRepository(db)
    first, created = repo.upsert_record(
        save.id, _record(), game_date=date(2026, 7, 2), schema=36
    )
    db.commit()
    assert created is True
    assert first.player_instance_id is not None
    instance = db.get(PlayerInstance, first.player_instance_id)
    assert instance is not None
    assert instance.fm_save_id == save.id
    assert instance.save_local_uid == "1001"
    assert instance.player.full_name == "Stable Player"

    # 新的仓库实例（清空批内缓存）重复写入同一条记录，必须复用同一身份。
    again, created_again = TransferLedgerRepository(db).upsert_record(
        save.id, _record(), game_date=date(2026, 7, 2), schema=36
    )
    db.commit()
    assert created_again is False
    assert again.player_instance_id == first.player_instance_id
    assert db.scalar(select(func.count()).select_from(PlayerInstance)) == 1
    assert db.scalar(select(func.count()).select_from(Player)) == 1


def test_ledger_identity_registration_does_not_default_currency_to_eur(
    db: Session, save: FmSave
) -> None:
    """身份登记的 flush 不能让 Transfer 的 EUR 列默认值生效。"""
    transfer, _ = TransferLedgerRepository(db).upsert_record(
        save.id, _record(), game_date=date(2026, 7, 2), schema=36
    )
    db.commit()
    assert transfer.player_instance_id is not None
    assert transfer.currency == "UNKNOWN"


def test_ledger_transfer_drives_learning_events_and_relationships(
    db: Session, save: FmSave
) -> None:
    """账本交易 → PlayerInstance → 学习事件 / 买卖双方画像 / 俱乐部关系。"""
    counts = TransferIncrementalSyncEngine(db).apply(
        save.id, _extraction(_record()), game_date=date(2026, 7, 2), schema=36
    )
    db.commit()
    assert counts["identity_linked"] == 1
    assert counts["identity_created"] == 1

    result = transfer_learning.process_incremental(db, save.id)
    assert result["events_created"] == 1
    assert result["profiles_updated"] == 2

    event = db.scalar(select(TransferLearningEvent))
    assert event is not None
    assert event.event_type == "TRANSFER_COMPLETED"
    assert event.verification_status == "CONFIRMED"
    assert event.player_instance_id is not None
    assert event.buying_club_id is not None
    assert event.selling_club_id is not None
    # 存档币种未知：金额不进入学习统计，原始金额仍可追溯。
    assert event.currency is None
    assert event.amount is None
    assert "1000000" in (event.evidence_json or "")
    assert db.scalar(select(func.count()).select_from(ClubTransferProfile)) == 2
    assert db.scalar(select(func.count()).select_from(ClubTransferRelationship)) == 1


def test_learning_update_keeps_other_pipeline_profile_keys(
    db: Session, save: FmSave
) -> None:
    """逐笔事件学习回写画像时，不能清空账本双向画像写入的键。"""
    import json

    from app.models import Club

    TransferIncrementalSyncEngine(db).apply(
        save.id, _extraction(_record()), game_date=date(2026, 7, 2), schema=36
    )
    db.commit()
    buyer = db.scalar(select(Club).where(Club.name == "Buyer FC"))
    db.add(
        ClubTransferProfile(
            fm_save_id=save.id,
            club_id=buyer.id,
            priority="global",
            sample_size=5,
            stats_json=json.dumps(
                {"ledger_bidirectional": {"sample_size": 5, "clause_learning": "DISABLED"}}
            ),
        )
    )
    db.commit()

    transfer_learning.process_incremental(db, save.id)

    profile = db.scalar(
        select(ClubTransferProfile).where(
            ClubTransferProfile.fm_save_id == save.id,
            ClubTransferProfile.club_id == buyer.id,
        )
    )
    stats = json.loads(profile.stats_json)
    assert stats["ledger_bidirectional"]["sample_size"] == 5
    assert stats["ledger_bidirectional"]["clause_learning"] == "DISABLED"
    assert stats["buying"]["completed"] == 1


def test_ledger_same_uid_across_saves_is_isolated(db: Session, save: FmSave) -> None:
    """同一 player_uid 出现在不同存档时是不同身份，学习和画像不串库。"""
    other = FmSave(
        user_id=save.user_id,
        name="另一个存档",
        game_version="FM27",
        game_build="test",
        is_active=True,
    )
    db.add(other)
    db.commit()

    first, _ = TransferLedgerRepository(db).upsert_record(
        save.id, _record(), game_date=date(2026, 7, 2), schema=36
    )
    second, _ = TransferLedgerRepository(db).upsert_record(
        other.id, _record(source_record_id="tm-other-1"), game_date=date(2026, 7, 2), schema=36
    )
    db.commit()

    assert first.player_instance_id != second.player_instance_id
    instance_a = db.get(PlayerInstance, first.player_instance_id)
    instance_b = db.get(PlayerInstance, second.player_instance_id)
    assert instance_a.fm_save_id == save.id
    assert instance_b.fm_save_id == other.id
    assert db.scalar(select(func.count()).select_from(PlayerInstance)) == 2

    result = transfer_learning.process_incremental(db, other.id)
    assert result["events_created"] == 1
    assert db.scalar(select(func.count()).select_from(TransferLearningEvent)) == 1
    cross = db.scalars(
        select(TransferLearningEvent).where(TransferLearningEvent.fm_save_id == save.id)
    ).all()
    assert cross == []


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


def test_ledger_persists_canonical_lowercase_transfer_type(
    db: Session, save: FmSave
) -> None:
    """账本内部常量是大写，但落库/接口协议必须统一为小写枚举。"""
    repo = TransferLedgerRepository(db)
    free, _ = repo.upsert_record(
        save.id,
        _record(
            source_record_id="tm-free-1",
            transfer_type="FREE_UNVERIFIED",
            seller_team_id=0xFFFFFFFF,
            seller_club_uid=None,
            seller_club_name=None,
            seller_nation_id=None,
            fee_raw=0,
        ),
        game_date=date(2026, 7, 2),
        schema=36,
    )
    loan, _ = repo.upsert_record(
        save.id,
        _record(
            source_record_id="tm-loan-1",
            transfer_type="LOAN",
            record_kind=3,
            fee_raw=None,
        ),
        game_date=date(2026, 7, 2),
        schema=36,
    )
    db.commit()

    assert free.transfer_type == "free_unverified"
    # 任务书 §5.3：FREE_UNVERIFIED 不是免费证据，未知费用必须是 NULL，不能写 0。
    assert free.base_fee is None
    assert loan.transfer_type == "loan"


def test_verified_free_transfer_persists_zero_fee(db: Session, save: FmSave) -> None:
    """只有具备真实免费转会证据的类型才允许把 base_fee 记为 0。"""
    repo = TransferLedgerRepository(db)
    free, _ = repo.upsert_record(
        save.id,
        _record(
            source_record_id="tm-free-verified-1",
            transfer_type="FREE",
            seller_team_id=0xFFFFFFFF,
            seller_club_uid=None,
            seller_club_name=None,
            seller_nation_id=None,
            fee_raw=0,
        ),
        game_date=date(2026, 7, 2),
        schema=36,
    )
    db.commit()
    assert free.base_fee == 0.0


def test_legacy_uppercase_types_stay_out_of_price_stats(
    db: Session, save: FmSave
) -> None:
    """历史大写 FREE/LOAN 行必须被识别为非成交价格类型，不能计入选价统计。"""
    from app.analytics.deals import category_of
    from app.analytics.transfers import TransferFilter, transfer_price_stats

    db.add_all(
        [
            Transfer(
                fm_save_id=save.id,
                source_record_id="legacy-free",
                player_name="Legacy Free",
                transfer_type="FREE",
                status="completed",
                transfer_date=date(2026, 6, 1),
                source="fm27_transfer_man",
                currency="EUR",
                base_fee=0.0,
                effective_fee=0.0,
            ),
            Transfer(
                fm_save_id=save.id,
                source_record_id="legacy-loan",
                player_name="Legacy Loan",
                transfer_type="LOAN",
                status="completed",
                transfer_date=date(2026, 6, 1),
                source="fm27_transfer_man",
                currency="EUR",
                base_fee=0.0,
                effective_fee=0.0,
            ),
            Transfer(
                fm_save_id=save.id,
                source_record_id="legacy-free-unverified",
                player_name="Legacy Free Unverified",
                transfer_type="FREE_UNVERIFIED",
                status="completed",
                transfer_date=date(2026, 6, 1),
                source="fm27_transfer_man",
                currency="EUR",
                base_fee=0.0,
                effective_fee=0.0,
            ),
            Transfer(
                fm_save_id=save.id,
                source_record_id="legacy-permanent",
                player_name="Legacy Permanent",
                transfer_type="PERMANENT",
                status="completed",
                transfer_date=date(2026, 6, 2),
                source="fm27_transfer_man",
                currency="EUR",
                base_fee=10_000_000.0,
                effective_fee=10_000_000.0,
            ),
        ]
    )
    db.commit()

    assert category_of(Transfer(status="completed", transfer_type="FREE")) == "free"
    assert (
        category_of(Transfer(status="completed", transfer_type="FREE_UNVERIFIED"))
        == "free_unverified"
    )
    assert category_of(Transfer(status="completed", transfer_type="LOAN")) == "loan"

    stats = transfer_price_stats(db, save.id, TransferFilter())
    assert stats["sample_size"] == 1
    assert stats["median"] == 10_000_000.0
    assert stats["excluded"]["by_category"].get("free") == 1
    assert stats["excluded"]["by_category"].get("free_unverified") == 1
    assert stats["excluded"]["by_category"].get("loan") == 1


def test_loan_ledger_record_learns_as_loan_event(db: Session, save: FmSave) -> None:
    """LOAN 记录必须生成 LOAN_COMPLETED 事件，而不是被当成永久转会。"""
    TransferIncrementalSyncEngine(db).apply(
        save.id,
        _extraction(
            _record(
                source_record_id="tm-loan-2",
                transfer_type="LOAN",
                record_kind=3,
                fee_raw=None,
            )
        ),
        game_date=date(2026, 7, 2),
        schema=36,
    )
    db.commit()

    transfer_learning.process_incremental(db, save.id)

    event = db.scalar(select(TransferLearningEvent))
    assert event is not None
    assert event.event_type == "LOAN_COMPLETED"
    assert event.transaction_type == "loan"


def test_unverified_free_is_not_learned_as_free(db: Session, save: FmSave) -> None:
    """任务书 4.4：未确认自由转会不能作为 free 样本进入学习。"""
    TransferIncrementalSyncEngine(db).apply(
        save.id,
        _extraction(
            _record(
                source_record_id="tm-free-2",
                transfer_type="FREE_UNVERIFIED",
                seller_team_id=0xFFFFFFFF,
                seller_club_uid=None,
                seller_club_name=None,
                seller_nation_id=None,
                fee_raw=0,
            )
        ),
        game_date=date(2026, 7, 2),
        schema=36,
    )
    db.commit()

    transfer_learning.process_incremental(db, save.id)

    event = db.scalar(select(TransferLearningEvent))
    assert event is not None
    assert event.transaction_type == "unknown"
    assert event.verification_status == "PARTIALLY_VERIFIED"


