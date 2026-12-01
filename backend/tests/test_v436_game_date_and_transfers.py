"""V4.3.6：游戏日期来源校验与 Deal Table 读取状态。

覆盖：
* Reader 报告的赛程日期不得进入 ``game_date``，只能作为未验证候选；
* 纯日期在 0 点/月末/年末/闰年与不同 observed_at 时区下保持不变；
* 没有可信游戏日期时 GameClock 返回 fallback + 参考日期，而不是把参考日期当游戏日期；
* Deal Table 读取状态按真实过程落库，读取失败不得显示为 0 条。
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone

from sqlalchemy import select

from app.ingestion.importer import ScanImporter
from app.ingestion.protocol import ScanMeta, ScanPayload
from app.models import ImportJob, PlayerInstance, PlayerSnapshot, RawDealRecord
from app.services import game_clock

from tests.helpers import player_row, scan_document, transfer_row


def _import(db, save, *, scan_id: str, observed: datetime, scan_extra: dict, doc_extra: dict | None = None):
    document = scan_document(
        scan_id=scan_id,
        when=observed,
        players=[player_row(f"U-{scan_id}", f"Player {scan_id}")],
    )
    document["scan"].update(scan_extra)
    document.update(doc_extra or {})
    result = ScanImporter(db).import_payload(save.id, ScanPayload.model_validate(document))
    db.commit()
    return result


def _latest_snapshot(db, save) -> PlayerSnapshot:
    return db.scalars(
        select(PlayerSnapshot)
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(PlayerInstance.fm_save_id == save.id)
        .order_by(PlayerSnapshot.id.desc())
    ).first()


def test_unverified_schedule_date_never_becomes_game_date(db, save) -> None:
    _import(
        db,
        save,
        scan_id="unverified-1",
        observed=datetime(2027, 8, 24, 12, tzinfo=timezone.utc),
        scan_extra={
            "game_date": "2027-08-21",
            "game_date_status": "unverified_schedule_reference",
            "game_date_candidates": [
                {
                    "date": "2027-08-21",
                    "source": "team_schedule_match_date",
                    "verification": "unverified",
                }
            ],
        },
    )

    snapshot = _latest_snapshot(db, save)
    assert snapshot.game_date is None
    assert snapshot.game_date_status == "unverified_schedule_reference"
    assert snapshot.game_date_candidate == date(2027, 8, 21)

    clock = game_clock.resolve(db, save.id)
    assert clock.game_date is None
    assert clock.is_fallback is True
    assert clock.reference_date == date(2027, 8, 21)
    assert clock.payload()["game_date"] is None


def test_verified_game_date_is_preserved(db, save) -> None:
    _import(
        db,
        save,
        scan_id="verified-1",
        observed=datetime(2027, 8, 24, 12, tzinfo=timezone.utc),
        scan_extra={"game_date": "2027-08-24", "game_date_status": "verified"},
    )

    snapshot = _latest_snapshot(db, save)
    assert snapshot.game_date == date(2027, 8, 24)
    assert game_clock.resolve(db, save.id).game_date == date(2027, 8, 24)


def test_pure_dates_are_timezone_independent(db, save) -> None:
    """纯日期不随 observed_at 的时区换算改变：0 点、23 点、月末、年末、闰年都保持原值。"""
    cases = [
        ("2026-12-01T00:00:00+00:00", date(2026, 12, 1)),
        ("2026-12-01T23:00:00-05:00", date(2026, 12, 1)),
        ("2026-12-31T23:30:00+09:00", date(2026, 12, 31)),
        ("2027-01-01T00:30:00+08:00", date(2027, 1, 1)),
        ("2028-02-29T12:00:00+00:00", date(2028, 2, 29)),
    ]
    for observed_text, expected in cases:
        observed = datetime.fromisoformat(observed_text)
        _import(
            db,
            save,
            scan_id=f"tz-{expected.isoformat()}",
            observed=observed,
            scan_extra={"game_date": expected.isoformat(), "game_date_status": "verified"},
        )
        row = db.scalars(
            select(PlayerSnapshot)
            .where(PlayerSnapshot.game_date == expected)
            .order_by(PlayerSnapshot.id.desc())
        ).first()
        assert row is not None, f"{observed_text} 的纯日期被改动"
        # 重新读回仍是同一天，不发生时区偏移。
        assert row.game_date == expected


def test_protocol_rejects_unverified_status_date() -> None:
    meta = ScanMeta.model_validate(
        {
            "scan_id": "proto-1",
            "observed_at": "2027-08-24T12:00:00Z",
            "game_date": "2027-08-21",
            "game_date_status": "unverified_schedule_reference",
        }
    )
    assert meta.game_date is None


def test_transfer_read_status_is_stored_and_not_zero(db, save) -> None:
    _import(
        db,
        save,
        scan_id="deal-unsupported",
        observed=datetime(2027, 8, 24, 12, tzinfo=timezone.utc),
        scan_extra={
            "game_date": "2027-08-24",
            "game_date_status": "verified",
        },
        doc_extra={
            "transfers_read_status": "LAYOUT_UNSUPPORTED",
            "transfer_diagnostics": {"raw_deal_records": 0, "table_status": "LAYOUT_UNSUPPORTED"},
        },
    )

    job = db.scalars(select(ImportJob).where(ImportJob.scan_id == "deal-unsupported")).one()
    assert job.transfer_read_status == "LAYOUT_UNSUPPORTED"
    assert job.transfer_count == 0
    assert '"raw_deal_records": 0' in job.transfer_counts_json


def test_agreed_transfer_without_date_is_not_fabricated(db, save) -> None:
    player = player_row("U-agreed", "Agreed Player")
    player["agreed_transfer"] = {"to_club_uid": "C2"}
    document = scan_document(
        scan_id="agreed-no-date",
        when=datetime(2027, 8, 24, 12, tzinfo=timezone.utc),
        players=[player],
    )
    document["scan"].update({"game_date": "2027-08-24", "game_date_status": "verified"})
    result = ScanImporter(db).import_payload(save.id, ScanPayload.model_validate(document))
    db.commit()

    assert result.transfers_created == 0
    assert any("缺少生效日期" in warning for warning in result.warnings)


def test_raw_deal_records_are_preserved_even_when_rejected(db, save) -> None:
    """原始 Deal 记录必须逐条保留；解析失败标注 REJECTED，而不是静默消失。"""
    document = scan_document(
        scan_id="raw-deal-1",
        when=datetime(2027, 8, 24, 12, tzinfo=timezone.utc),
        players=[player_row("U-raw", "Raw Player")],
    )
    document["scan"].update({"game_date": "2027-08-24", "game_date_status": "verified"})
    document["transfers"] = [{"player_name": "缺少必填字段的原始记录"}]

    ScanImporter(db).import_payload(save.id, ScanPayload.model_validate(document))
    db.commit()

    raw = db.scalars(select(RawDealRecord)).all()
    assert len(raw) == 1
    assert raw[0].read_status == "REJECTED"
    assert "缺少必填字段" in raw[0].raw_json


def _import_transfer_scan(db, save, *, scan_id: str, transfers: list[dict]) -> ImportJob:
    document = scan_document(
        scan_id=scan_id,
        when=datetime(2027, 8, 24, 12, tzinfo=timezone.utc),
        players=[player_row("P1", "Known Player")],
        transfers=transfers,
    )
    document["scan"].update({"game_date": "2027-08-24", "game_date_status": "verified"})
    document["transfers_read_status"] = "PARTIAL_DATA"
    document["transfer_diagnostics"] = {
        "raw_deal_records": 5,
        "shape_hits": 6,
        "identity_matched": 2,
        "identity_unresolved": 3,
        "table_status": "PARTIAL_DATA",
    }
    ScanImporter(db).import_payload(save.id, ScanPayload.model_validate(document))
    db.commit()
    return db.scalars(select(ImportJob).where(ImportJob.scan_id == scan_id)).one()


def test_transfer_diagnostics_count_each_layer(db, save) -> None:
    """七项诊断必须逐层计数：原始、解析、身份匹配/失败、去重、入库、展示。"""
    job = _import_transfer_scan(
        db,
        save,
        scan_id="diag-1",
        transfers=[
            transfer_row("T1", "P1", "Known Player", fee=1_000_000),
            transfer_row("T2", "P-unknown", "Unknown Player", fee=None, status="agreed"),
        ],
    )

    counts = json.loads(job.transfer_counts_json)
    assert job.transfer_read_status == "PARTIAL_DATA"
    assert counts["raw_deal_records"] == 5
    assert counts["parsed_records"] == 2
    assert counts["identity_matched"] == 1
    assert counts["identity_unresolved"] == 1
    assert counts["deduplicated"] == 0
    assert counts["stored"] == 2
    assert counts["displayed"] == 2


def test_transfer_rescan_is_idempotent_and_counts_deduplicated(db, save) -> None:
    """同一交易重复扫描不得重复入库：第二次计入去重，入库与展示数量保持不变。"""
    transfer = transfer_row("T1", "P1", "Known Player", fee=1_000_000)
    _import_transfer_scan(db, save, scan_id="diag-first", transfers=[transfer])
    second = _import_transfer_scan(db, save, scan_id="diag-second", transfers=[transfer])

    counts = json.loads(second.transfer_counts_json)
    assert second.transfer_count == 0
    assert counts["deduplicated"] == 1
    assert counts["stored"] == 0
    assert counts["displayed"] == 1


def test_transfer_source_conflict_is_reported_and_not_overwritten(db, save) -> None:
    """同一交易 ID 的金额/日期冲突必须显式报告，且不用新来源覆盖既有记录。"""
    from app.models import Transfer

    _import_transfer_scan(
        db,
        save,
        scan_id="conflict-first",
        transfers=[transfer_row("T1", "P1", "Known Player", fee=1_000_000, when="2026-07-01")],
    )
    second = _import_transfer_scan(
        db,
        save,
        scan_id="conflict-second",
        transfers=[transfer_row("T1", "P1", "Known Player", fee=2_000_000, when="2026-07-02")],
    )

    counts = json.loads(second.transfer_counts_json)
    assert counts["conflicts"] == 1
    stored = db.scalars(select(Transfer).where(Transfer.source_record_id == "T1")).one()
    assert float(stored.effective_fee or 0) == 1_000_000
    assert stored.transfer_date == date(2026, 7, 1)
