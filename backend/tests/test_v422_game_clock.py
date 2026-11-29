"""V4.2.2：统一游戏时间（SaveGameClock）回归测试。

覆盖任务书要求的场景：存档日期早于/晚于电脑日期、日期缺失、A/B 隔离、A/B/A 切换、
游戏日期变化后缓存失效、来源不可信时不得把 observed_at 当游戏日期。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from app.ingestion.importer import ScanImporter
from app.ingestion.protocol import ScanPayload
from app.models import CaptureRun, FmSave, User
from app.services import game_clock, query_cache

from tests.helpers import player_row, scan_document


def _add_save(db, name: str, build: str = "26577676") -> FmSave:
    user = db.scalar(select(User).where(User.username == "local"))
    if user is None:
        user = User(username="local", display_name="local")
        db.add(user)
        db.commit()
    save = FmSave(user_id=user.id, name=name, game_version="27.1", game_build=build, is_active=False)
    db.add(save)
    db.commit()
    return save


def _import(db, save: FmSave, name: str, game_date: date | None) -> None:
    doc = scan_document(
        scan_id=f"clock-{save.id}-{name}-{game_date}",
        when=datetime(2026, 11, 20, 12, tzinfo=timezone.utc),
        players=[player_row(f"U-{save.id}-{name}", name)],
    )
    if game_date is None:
        doc["scan"].pop("game_date")
    else:
        doc["scan"]["game_date"] = game_date.isoformat()
    ScanImporter(db).import_payload(save.id, ScanPayload.model_validate(doc))
    db.commit()


def test_game_date_earlier_than_system_clock(db, save) -> None:
    _import(db, save, "EARLY", date(2020, 1, 15))
    clock = game_clock.resolve(db, save.id)
    assert clock.game_date == date(2020, 1, 15)
    assert clock.source == "snapshot"
    assert clock.confidence == "high"
    assert clock.is_fallback is False
    assert game_clock.reference_date(db, save.id) == date(2020, 1, 15)


def test_game_date_later_than_system_clock(db, save) -> None:
    future = date.today() + timedelta(days=400)
    _import(db, save, "LATE", future)
    clock = game_clock.resolve(db, save.id)
    assert clock.game_date == future
    assert clock.is_fallback is False


def test_missing_game_date_is_flagged_fallback(db, save) -> None:
    """没有任何 game_date 时必须显式 fallback，不能伪装成可信游戏日期。"""
    _import(db, save, "NODATE", None)
    clock = game_clock.resolve(db, save.id)
    assert clock.is_fallback is True
    assert clock.source == "system_clock_fallback"
    assert clock.confidence == "none"
    assert clock.game_date == date.today()
    payload = clock.payload()
    assert payload["is_fallback"] is True
    assert payload["warning"]
    assert payload["observed_at"] is None


def test_observed_at_is_never_used_as_game_date(db, save) -> None:
    """有真实 observed_at（2026-11-20）但无 game_date 时，不得把观测日冒充游戏日。"""
    _import(db, save, "OBSONLY", None)
    clock = game_clock.resolve(db, save.id)
    assert clock.game_date != date(2026, 11, 20)
    assert clock.is_fallback is True


def test_saves_are_isolated_and_ab_a_switch_is_stable(db, save) -> None:
    second = _add_save(db, "Second Save")
    _import(db, save, "A", date(2026, 7, 14))
    _import(db, second, "B", date(2027, 1, 5))

    a_first = game_clock.resolve(db, save.id)
    b_clock = game_clock.resolve(db, second.id)
    a_again = game_clock.resolve(db, save.id)

    assert a_first.game_date == date(2026, 7, 14)
    assert b_clock.game_date == date(2027, 1, 5)
    assert a_again.game_date == date(2026, 7, 14)
    assert a_again.save_identity.startswith(f"{save.id}:")
    assert b_clock.save_identity.startswith(f"{second.id}:")


def test_new_game_date_invalidates_cached_clock(db, save) -> None:
    _import(db, save, "STEP1", date(2026, 7, 14))
    assert game_clock.resolve(db, save.id).game_date == date(2026, 7, 14)

    _import(db, save, "STEP2", date(2026, 8, 20))
    assert game_clock.resolve(db, save.id).game_date == date(2026, 8, 20)


def test_trusted_capture_run_used_when_no_snapshot_date(db, save) -> None:
    """快照缺少 game_date 时，可信捕获记录的日期可以作为来源。"""
    _import(db, save, "CAP", None)
    db.add(
        CaptureRun(
            fm_save_id=save.id,
            game_date=date(2026, 9, 1),
            reader_version="0.1.0",
            game_build="26577676",
            scan_scope="players",
            status="succeeded",
        )
    )
    db.commit()
    query_cache.clear()

    clock = game_clock.resolve(db, save.id)
    assert clock.game_date == date(2026, 9, 1)
    assert clock.source == "capture_run"
    assert clock.is_fallback is False
