"""V6.6.10：注册变更（fm27_club_join）默认不进入转会记录与学习样本。"""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.models import FmSave, Transfer


def _registration_change(db: Session, save: FmSave) -> None:
    db.add(
        Transfer(
            fm_save_id=save.id,
            source_record_id="cj-test-1",
            player_name="注册变更球员",
            from_club_name=None,
            to_club_name="某俱乐部",
            transfer_type="UNKNOWN",
            status="completed",
            transfer_date=date(2026, 2, 2),
            season="2025/26",
            currency="EUR",
            source="fm27_club_join",
        )
    )
    db.commit()


def test_registration_changes_excluded_from_transfers_by_default(client, db, save):
    _registration_change(db, save)
    body = client.get(f"/api/v1/transfers?save_id={save.id}&status=all").json()
    assert all(item["source"] != "fm27_club_join" for item in body["items"])

    included = client.get(
        f"/api/v1/transfers?save_id={save.id}&status=all&include_registration_changes=true"
    ).json()
    assert any(item["source"] == "fm27_club_join" for item in included["items"])
