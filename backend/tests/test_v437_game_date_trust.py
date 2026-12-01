"""V4.3.7 Phase 1-2：游戏日期可信度模型与业务隔离回归测试。

覆盖任务书要求：

* 统一可信等级 ``VERIFIED_GAME_DATE`` / ``OCR_VERIFIED_GAME_DATE`` /
  ``SAVE_VERIFIED_GAME_DATE`` / ``SYSTEM_FALLBACK`` / ``UNKNOWN``；
* ``is_verified`` / ``evidence`` / ``failure_reason`` 元数据；
* 00:00 / 00:01 / 23:59 边界不跨日；
* 未验证候选与系统回退都不得被当作可信游戏日期；
* 不可信时合同分桶与引援评分暂停，而不是用电脑日期推算。
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import select

from app.analytics.recruitment import _months_until
from app.analytics.squad import RosterPlayer, contract_monitoring
from app.ingestion.importer import ScanImporter
from app.ingestion.protocol import ScanPayload
from app.models import FmSave, User
from app.services import game_clock, query_cache

from tests.helpers import player_row, scan_document


def _add_save(db, name: str) -> FmSave:
    user = db.scalar(select(User).where(User.username == "local"))
    if user is None:
        user = User(username="local", display_name="local")
        db.add(user)
        db.commit()
    save = FmSave(user_id=user.id, name=name, game_version="27.1", game_build="26620374", is_active=False)
    db.add(save)
    db.commit()
    return save


def _import(
    db,
    save: FmSave,
    name: str,
    *,
    game_date: date | None,
    status: str | None = None,
    source: str | None = None,
    when: datetime | None = None,
    candidate: date | None = None,
) -> None:
    doc = scan_document(
        scan_id=f"v437-{save.id}-{name}",
        when=when or datetime(2026, 11, 20, 12, tzinfo=timezone.utc),
        players=[player_row(f"U-{save.id}-{name}", name)],
    )
    if game_date is None:
        doc["scan"].pop("game_date")
    else:
        doc["scan"]["game_date"] = game_date.isoformat()
    if status is not None:
        doc["scan"]["game_date_status"] = status
    if source is not None:
        doc["scan"]["game_date_source"] = source
    if candidate is not None:
        doc["scan"]["game_date_candidates"] = [
            {"date": candidate.isoformat(), "source": "team_schedule_match_date", "verification": "unverified"}
        ]
    ScanImporter(db).import_payload(save.id, ScanPayload.model_validate(doc))
    db.commit()
    query_cache.clear()


def test_verified_snapshot_exposes_trust_fields(db, save) -> None:
    _import(db, save, "VERIFIED", game_date=date(2027, 8, 24), status="verified", source="protocol_game_date")
    clock = game_clock.resolve(db, save.id)
    assert clock.is_verified is True
    assert clock.trust is game_clock.GameDateTrust.VERIFIED_GAME_DATE
    assert clock.failure_reason is None
    payload = clock.payload()
    assert payload["is_verified"] is True
    assert payload["trust"] == "VERIFIED_GAME_DATE"
    assert payload["evidence"]
    assert game_clock.trusted_date(db, save.id) == date(2027, 8, 24)


def test_screen_ocr_source_maps_to_ocr_trust(db, save) -> None:
    _import(db, save, "OCR", game_date=date(2027, 8, 24), status="verified", source="screen_ocr")
    clock = game_clock.resolve(db, save.id)
    assert clock.trust is game_clock.GameDateTrust.OCR_VERIFIED_GAME_DATE
    assert clock.is_verified is True
    assert clock.payload()["trust"] == "OCR_VERIFIED_GAME_DATE"


def test_save_file_source_maps_to_save_trust(db, save) -> None:
    _import(db, save, "SAVE", game_date=date(2027, 8, 24), status="verified", source="save_file")
    clock = game_clock.resolve(db, save.id)
    assert clock.trust is game_clock.GameDateTrust.SAVE_VERIFIED_GAME_DATE
    assert clock.is_verified is True


def test_unverified_schedule_candidate_is_never_trusted(db, save) -> None:
    _import(
        db,
        save,
        "SCHEDULE",
        game_date=date(2027, 8, 21),
        status="unverified_schedule_reference",
        candidate=date(2027, 8, 21),
    )
    clock = game_clock.resolve(db, save.id)
    assert clock.is_verified is False
    assert clock.game_date is None
    assert clock.trust is game_clock.GameDateTrust.UNKNOWN
    assert clock.reference_date == date(2027, 8, 21)
    assert clock.failure_reason == "only_unverified_candidate_date"
    assert game_clock.trusted_date(db, save.id) is None


def test_system_fallback_is_flagged_and_not_trusted(db, save) -> None:
    _import(db, save, "NODATE", game_date=None)
    clock = game_clock.resolve(db, save.id)
    assert clock.is_fallback is True
    assert clock.is_verified is False
    assert clock.trust is game_clock.GameDateTrust.SYSTEM_FALLBACK
    assert clock.failure_reason == "no_game_date_source_available"
    assert game_clock.trusted_date(db, save.id) is None
    assert clock.payload()["warning"]


def test_midnight_boundaries_do_not_shift_day(db, save) -> None:
    """00:00 / 00:01 / 23:59 都必须是同一个游戏日期，不因时区换算跨到前一天。"""
    for hour, minute, scan in ((0, 0, "MIDNIGHT"), (0, 1, "ONE_MIN"), (23, 59, "LAST_MIN")):
        when = datetime(2027, 8, 24, hour, minute, tzinfo=timezone.utc)
        _import(db, save, scan, game_date=date(2027, 8, 24), when=when)
        clock = game_clock.resolve(db, save.id)
        assert clock.game_date == date(2027, 8, 24)
        assert clock.game_date.isoformat() == "2027-08-24"


def test_month_end_year_end_and_leap_day_are_preserved(db, save) -> None:
    for expected, scan in (
        (date(2028, 2, 29), "LEAP"),
        (date(2027, 12, 31), "YEAR_END"),
        (date(2027, 1, 31), "MONTH_END"),
    ):
        _import(db, save, scan, game_date=expected)
        assert game_clock.trusted_date(db, save.id) == expected


def test_contract_buckets_pause_without_trusted_date(db) -> None:
    players = [
        RosterPlayer(
            instance_id=1,
            name="Test Player",
            position="ST",
            slot="ST",
            position_group="attack",
            age=25,
            ca=150,
            pa=170,
            market_value=10_000_000,
            wage=40_000,
            contract_end=date(2028, 6, 30),
            minutes_played=1800,
            appearances=20,
        )
    ]
    result = contract_monitoring(players, None)
    assert result["available"] is False
    assert result["today"] is None
    assert result["buckets"]["6m"] == []
    assert result["buckets"]["12m"] == []
    assert len(result["buckets"]["unknown"]) == 1
    assert result["reason"]


def test_recruitment_months_are_unknown_without_game_date() -> None:
    assert _months_until(date(2028, 6, 30), None) is None
    assert _months_until(date(2028, 6, 30), date(2027, 8, 24)) == 10
