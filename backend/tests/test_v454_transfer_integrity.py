"""V4.5.4 转会完整性与条款覆盖测试。

覆盖：重复导入幂等、同日多笔、相同 source_record_id、跨存档同名/同 ID 隔离、
待生效交易不进入成交统计、不完整记录被拒绝、条款五态与支付结果限制。
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ingestion.transfer_history import import_transfer_rows
from app.models import FmSave, Transfer, TransferFeeComponent, User
from app.services import clause_coverage, transfer_integrity, transfer_ledger_adapter
from app.services.transfer_clauses import FIXED_FEE, upsert_clause


def _row(**overrides) -> dict:
    base = {
        "player_name": "Alpha Player",
        "status": "completed",
        "transfer_type": "permanent",
        "transfer_date": "2026-06-01",
        "from_club_name": "Seller FC",
        "to_club_name": "Buyer FC",
        "base_fee": "2,500,000",
        "currency": "EUR",
        "source_record_id": "rec-1",
    }
    base.update(overrides)
    return base


def _import(db: Session, save: FmSave, rows: list[dict]):
    report = import_transfer_rows(db, save.id, rows, source_name="test_source", source_kind="import")
    db.commit()
    return report


def test_reimport_is_idempotent(save: FmSave, db: Session) -> None:
    first = _import(db, save, [_row()])
    second = _import(db, save, [_row()])
    assert first.imported == 1
    assert second.imported == 0
    assert second.duplicates == 1
    assert db.scalar(select(func.count()).select_from(Transfer)) == 1


def test_same_day_multiple_transfers_are_kept_separate(save: FmSave, db: Session) -> None:
    report = _import(
        db,
        save,
        [
            _row(source_record_id="d1", player_name="Player One"),
            _row(source_record_id="d2", player_name="Player Two"),
        ],
    )
    assert report.imported == 2
    assert db.scalar(select(func.count()).select_from(Transfer)) == 2


def test_same_source_id_is_duplicate_even_if_content_differs(save: FmSave, db: Session) -> None:
    _import(db, save, [_row(source_record_id="x1")])
    report = _import(db, save, [_row(source_record_id="x1", player_name="Different Name")])
    assert report.imported == 0
    assert report.duplicates == 1
    assert db.scalar(select(func.count()).select_from(Transfer)) == 1


def test_cross_save_same_record_id_is_isolated(save: FmSave, db: Session) -> None:
    user = db.get(User, save.user_id)
    other = FmSave(user_id=user.id, name="另一个存档", is_active=False)
    db.add(other)
    db.commit()
    _import(db, save, [_row(source_record_id="shared-1")])
    _import(db, other, [_row(source_record_id="shared-1")])
    assert db.scalar(select(func.count()).select_from(Transfer)) == 2
    audit = transfer_integrity.audit(db, save.id)
    assert audit["total"] == 1
    assert audit["checks"]["source_id_unique_per_save"] is True
    other_audit = transfer_integrity.audit(db, other.id)
    assert other_audit["total"] == 1
    # 同一 record_id 出现在两个存档中：允许，但审计必须如实报告共享数量。
    assert audit["cross_save_shared_record_ids"] == 1


def test_pending_transfer_is_not_counted_as_completed(save: FmSave, db: Session) -> None:
    _import(
        db,
        save,
        [
            _row(source_record_id="p1", status="agreed", player_name="Pending Player"),
            _row(source_record_id="p2", player_name="Done Player"),
        ],
    )
    summary = transfer_ledger_adapter.status_summary(db, save.id)
    assert summary["completed"] == 1
    assert summary["pending"] == 1
    audit = transfer_integrity.audit(db, save.id)
    assert audit["pending_ids"]
    normalized = transfer_integrity.normalize_save_amounts(db, save.id)
    assert normalized["transfers"] == 1  # 只有已完成交易进入归一化


def test_normalization_pages_through_all_transfers(save: FmSave, db: Session) -> None:
    """分页参数是单批大小，不是总量上限：超过 5,000 条也要全部覆盖。"""
    _import(
        db,
        save,
        [
            _row(source_record_id=f"page-{index}", player_name=f"Player {index}")
            for index in range(5)
        ],
    )
    result = transfer_integrity.normalize_save_amounts(db, save.id, limit=2)
    assert result["transfers"] == 5
    assert result["pages"] == 3
    assert result["records"] == 5


def test_incomplete_record_is_rejected(save: FmSave, db: Session) -> None:
    row = _row(source_record_id="bad-1")
    row.pop("currency")
    row["base_fee"] = "2500000"
    report = _import(db, save, [row])
    assert report.imported == 0
    assert report.rejected == 1
    assert any(error.code == "missing_currency" for error in report.errors)


def test_audit_reports_similar_records_without_merging(save: FmSave, db: Session) -> None:
    _import(db, save, [_row(source_record_id="s1")])
    # 直接写入第二条"相似但 source_record_id 不同"的记录，模拟不同来源的重复条目。
    db.add(
        Transfer(
            fm_save_id=save.id,
            source_record_id="s2",
            player_name="Alpha Player",
            from_club_name="Seller FC",
            to_club_name="Buyer FC",
            transfer_type="permanent",
            status="completed",
            transfer_date=date(2026, 6, 1),
            currency="EUR",
            base_fee=2_500_000,
            source="other_import",
        )
    )
    db.commit()
    audit = transfer_integrity.audit(db, save.id)
    assert audit["duplicate_source_ids"] == []
    assert len(audit["similar_groups"]) == 1
    assert db.scalar(select(func.count()).select_from(Transfer)) == 2


def test_clause_coverage_statuses(save: FmSave, db: Session) -> None:
    _import(db, save, [_row(source_record_id="c1")])
    transfer = db.scalar(select(Transfer))
    upsert_clause(
        db,
        save.id,
        transfer_id=transfer.id,
        clause_type=FIXED_FEE,
        amount=2_500_000,
        currency="EUR",
        source="import",
        verification_status="IMPORTED",
        raw_value="2,500,000",
    )
    db.commit()
    report = clause_coverage.clause_coverage(db, save.id)
    items = {item["key"]: item for item in report["items"]}
    assert items["base_fee"]["status"] == "READ_COMPLETE"
    assert items["loan_fee"]["status"] == "TERMS_UNKNOWN"
    assert items["league_appearance_bonus"]["status"] == "TERMS_INACCESSIBLE"
    assert report["overall_status"] in {"TERMS_PARTIAL", "READ_COMPLETE"}


def test_clause_coverage_without_rows_is_unknown(save: FmSave, db: Session) -> None:
    _import(db, save, [_row(source_record_id="c2")])
    report = clause_coverage.clause_coverage(db, save.id)
    items = {item["key"]: item for item in report["items"]}
    assert items["base_fee"]["status"] in {"TERMS_UNKNOWN", "TERMS_PARTIAL"}
    assert items["option_to_buy"]["status"] != "CONFIRMED_NONE"


def test_payment_outcomes_not_available_without_real_payments(save: FmSave, db: Session) -> None:
    _import(db, save, [_row(source_record_id="pay1")])
    transfer = db.scalar(select(Transfer))
    db.add(
        TransferFeeComponent(
            transfer_id=transfer.id,
            component_type="INSTALLMENT",
            amount=1_000_000,
            status="scheduled",
        )
    )
    db.commit()
    report = clause_coverage.payment_outcomes(db, save.id)
    # PR #57 合并后结果表存在但没有真实记录时为 EMPTY；合并前为 NOT_AVAILABLE。
    assert report["status"] in {"NOT_AVAILABLE", "EMPTY"}
    assert report["status"] != "AVAILABLE"
    assert report["predictions_separated"] is True

    component = db.scalar(select(TransferFeeComponent))
    component.status = "paid"
    db.commit()
    partial = clause_coverage.payment_outcomes(db, save.id)
    assert partial["status"] == "PARTIAL"


def test_ledger_adapter_capabilities_are_explicit() -> None:
    caps = transfer_ledger_adapter.capabilities()
    assert "ledger_module" in caps
    assert caps["clause_outcomes"] is False or caps["clause_outcomes"] is True
    assert caps["note"]
