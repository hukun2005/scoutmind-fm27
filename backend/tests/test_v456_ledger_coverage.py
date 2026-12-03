"""V4.5.6 全球历史转会覆盖率审计测试。"""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.models import FmSave, Transfer, TransferClause
from app.services import ledger_coverage


def _transfer(save: FmSave, **kwargs) -> Transfer:
    defaults = dict(
        fm_save_id=save.id,
        source_record_id=kwargs.pop("source_record_id", "rid-1"),
        player_name="Test Player",
        player_uid=kwargs.pop("player_uid", "p-1"),
        from_club_name="Seller",
        from_club_uid="c-1",
        to_club_name="Buyer",
        to_club_uid="c-2",
        transfer_type=kwargs.pop("transfer_type", "permanent"),
        status=kwargs.pop("status", "completed"),
        transfer_date=kwargs.pop("transfer_date", date(2027, 7, 1)),
        source="fm27_transfer_man",
        verification_status="VERIFIED",
        terms_status=kwargs.pop("terms_status", "NOT_STORED"),
    )
    defaults.update(kwargs)
    return Transfer(**defaults)


def test_coverage_reports_missing_and_classification(db: Session, save: FmSave) -> None:
    db.add_all(
        [
            _transfer(save, source_record_id="r1", transfer_type="permanent"),
            _transfer(
                save,
                source_record_id="r2",
                transfer_type="loan",
                status="pending",
            ),
            _transfer(
                save,
                source_record_id="r3",
                transfer_type="free_unverified",
                player_uid="",
                to_club_name=None,
                to_club_uid=None,
            ),
            _transfer(
                save,
                source_record_id="r4",
                transfer_type="",
                terms_status="PARTIAL",
            ),
        ]
    )
    db.add(
        TransferClause(
            fm_save_id=save.id,
            transfer_id=1,
            clause_type="APPEARANCE_FEE",
            amount=1000.0,
            mandatory=False,
            conditional=True,
            source="fm27_transfer_man",
            verification_status="VERIFIED",
            raw_value="fee=1000;appearances=10",
            dedupe_key="k1",
        )
    )
    db.commit()

    body = ledger_coverage.audit_ledger(db, save.id)
    assert body["declared_total"] is None
    assert body["read_total"] == 4
    assert body["completed"] == 3
    assert body["pending"] == 1
    assert body["classification"]["free_unverified"] == 1
    assert body["classification"]["loan"] == 1
    assert body["classification"]["paid_transfer"] == 1
    assert body["unknown_transfer_types"] == 1
    assert body["missing"]["transfer_date"] == 0
    assert body["missing"]["player_uid"] == 1
    assert body["missing"]["buyer_identity"] == 1
    assert body["terms"]["parse_failures"] == 1
    assert body["terms"]["clauses_total"] == 1
    assert body["terms"]["no_evidence_types"]["WAGE_CONTRIBUTION"] == "NO_EVIDENCE"
    assert body["checks"]["free_requires_evidence"] is True


def test_declared_rows_none_without_path() -> None:
    assert ledger_coverage.declared_transfer_rows(None) is None
    assert ledger_coverage.declared_transfer_rows("Z:/missing.fm") is None
