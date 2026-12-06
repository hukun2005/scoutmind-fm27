from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CaptureHealth, FmSave, RawTransferObservation
from app.services import raw_transfer_ledger as raw


def _record(
    *,
    source_record_id: str = "tm-1",
    transaction_status: str = "COMPLETED",
    player_uid: str = "2000000001",
    buyer: str = "618",
    seller: str = "19",
    kind: int = 2,
    fee: int | None = 12_000_000,
    payload_note: str = "v1",
) -> SimpleNamespace:
    def to_dict() -> dict:
        return {
            "source_record_id": source_record_id,
            "player_uid": player_uid,
            "buyer_club_uid": buyer,
            "seller_club_uid": seller,
            "record_kind": kind,
            "transaction_status": transaction_status,
            "fee_raw": fee,
            "note": payload_note,
        }

    return SimpleNamespace(
        source_record_id=source_record_id,
        player_uid=player_uid,
        buyer_club_uid=buyer,
        seller_club_uid=seller,
        transaction_status=transaction_status,
        transfer_type="PERMANENT",
        verification="VERIFIED",
        raw_payload={"fee": fee, "note": payload_note},
        to_dict=to_dict,
    )


def test_map_status_covers_lifecycle() -> None:
    assert raw.map_status("COMPLETED") == raw.STATUS_COMPLETED
    assert raw.map_status("PENDING") == raw.STATUS_NEGOTIATING
    assert raw.map_status("CANCELLED") == raw.STATUS_CANCELLED
    assert raw.map_status("REJECTED") == raw.STATUS_REJECTED
    assert raw.map_status(None) == raw.STATUS_UNKNOWN
    assert set(raw.STATUS_MAP.values()) <= raw.LIFECYCLE_STATUSES


def test_record_observations_append_only_and_idempotent(db: Session, save: FmSave) -> None:
    records = [_record(), _record(source_record_id="tm-2", transaction_status="PENDING")]
    first = raw.record_observations(db, save.id, records, save_scope_key="scope-a")
    db.commit()
    assert first.created == 2
    assert first.existing == 0
    assert first.status_counts == {"COMPLETED": 1, "NEGOTIATING": 1}

    # 重复扫描同一批：不新增
    again = raw.record_observations(db, save.id, records, save_scope_key="scope-a")
    assert again.created == 0
    assert again.existing == 2

    rows = db.scalars(
        select(RawTransferObservation).where(RawTransferObservation.fm_save_id == save.id)
    ).all()
    assert len(rows) == 2


def test_status_change_creates_new_snapshot(db: Session, save: FmSave) -> None:
    raw.record_observations(db, save.id, [_record(transaction_status="PENDING")])
    db.commit()
    # 同一笔交易状态推进到 COMPLETED：应产生新快照，旧快照保留
    raw.record_observations(db, save.id, [_record(transaction_status="COMPLETED")])
    db.commit()
    rows = db.scalars(
        select(RawTransferObservation)
        .where(RawTransferObservation.fm_save_id == save.id)
        .order_by(RawTransferObservation.id)
    ).all()
    assert [r.transfer_status for r in rows] == ["NEGOTIATING", "COMPLETED"]


def test_payload_change_creates_new_snapshot(db: Session, save: FmSave) -> None:
    raw.record_observations(db, save.id, [_record(payload_note="v1", fee=10)])
    db.commit()
    raw.record_observations(db, save.id, [_record(payload_note="v2", fee=12)])
    db.commit()
    rows = db.scalars(
        select(RawTransferObservation).where(RawTransferObservation.fm_save_id == save.id)
    ).all()
    assert len(rows) == 2


def test_observation_preserves_raw_payload_and_hash(db: Session, save: FmSave) -> None:
    raw.record_observations(
        db,
        save.id,
        [_record()],
        save_scope_key="scope-a",
        game_version="27.1.1+2511875",
        game_date=date(2026, 8, 17),
        observed_at=datetime(2026, 8, 17, 12, 0, 0),
    )
    db.commit()
    row = db.scalar(select(RawTransferObservation).where(RawTransferObservation.fm_save_id == save.id))
    assert row is not None
    assert row.raw_payload_hash
    assert '"fee": 12000000' in row.raw_payload_json.replace(",", ", ")
    assert row.transfer_status == "COMPLETED"
    assert row.game_version == "27.1.1+2511875"
    assert row.player_uid == "2000000001"
    assert row.buyer_club_uid == "618"
    assert row.seller_club_uid == "19"


def test_saves_are_isolated(db: Session, save: FmSave) -> None:
    other = FmSave(user_id=save.user_id, name="另一个", game_version="27.0", game_build="test")
    db.add(other)
    db.commit()
    raw.record_observations(db, save.id, [_record()], save_scope_key="a")
    raw.record_observations(db, other.id, [_record()], save_scope_key="b")
    db.commit()
    a = db.scalars(select(RawTransferObservation).where(RawTransferObservation.fm_save_id == save.id)).all()
    b = db.scalars(select(RawTransferObservation).where(RawTransferObservation.fm_save_id == other.id)).all()
    assert len(a) == 1 and len(b) == 1


def test_capture_health_upsert(db: Session, save: FmSave) -> None:
    raw.update_capture_health(
        db,
        save.id,
        save_scope_key="scope-a",
        current_save_id="scope-a",
        discovered_count=100,
        completed_count=60,
        saved_count=100,
        scan_health=raw.SCAN_HEALTH_OK,
    )
    db.commit()
    row = db.scalar(select(CaptureHealth).where(CaptureHealth.fm_save_id == save.id))
    assert row is not None
    assert row.scan_health == "OK"
    assert row.discovered_count == 100

    raw.update_capture_health(
        db,
        save.id,
        save_scope_key="scope-a",
        current_save_id="scope-a",
        discovered_count=0,
        completed_count=0,
        saved_count=0,
        scan_health=raw.SCAN_HEALTH_FAILED,
        error="boom",
        success=False,
    )
    db.commit()
    rows = db.scalars(select(CaptureHealth).where(CaptureHealth.fm_save_id == save.id)).all()
    assert len(rows) == 1  # upsert 不新增行
    assert rows[0].scan_health == "FAILED"
    assert rows[0].last_error == "boom"
    payload = raw.health_payload(rows[0])
    assert payload["scan_health"] == "FAILED"


def test_capture_health_api(client, db: Session, save: FmSave) -> None:
    raw.record_observations(db, save.id, [_record()], save_scope_key="s")
    raw.update_capture_health(
        db,
        save.id,
        save_scope_key="s",
        current_save_id="s",
        discovered_count=1,
        completed_count=1,
        saved_count=1,
        scan_health=raw.SCAN_HEALTH_OK,
    )
    db.commit()
    response = client.get("/api/v1/transfer-ledger/capture-health")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["scan_health"] == "OK"
    assert body["raw_observation_rows"] == 1
    assert body["raw_observation_completed"] == 1
