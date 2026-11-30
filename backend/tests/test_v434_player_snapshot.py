"""V4.3.4 Phase 3：球员快照与成长分析的补充审计测试。

已有测试覆盖 append-only、latest_snapshot_id、canonical 选点与榜单分页（见
``test_ingestion.py``、``test_v332_latest_snapshot.py``、``test_v421_development_board.py``、
``test_sm061c_canonical_timeline.py``）。这里只补四个此前没有直接断言的行为：

* 成长榜单按存档隔离，同名球员不跨存档合并；
* 缺少 game_date 时，时间轴回退到 observed_at 的日期；
* 同一游戏日多次扫描是同一个观测点，不构成成长区间；
* U21 高潜自动关注规则（青训新星识别）只追加且幂等。
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select

from app.analytics.development import development_board, growth_profile
from app.ingestion.importer import ScanImporter
from app.ingestion.protocol import ScanPayload
from app.models import FmSave, Player, PlayerInstance, WatchlistItem
from app.quality.dedup import build_canonicals
from app.services import watchlist

from tests.helpers import player_row, scan_document


def _import(db, save: FmSave, scan_id: str, when: datetime, players: list[dict], game_date: bool = True) -> None:
    document = scan_document(scan_id=scan_id, when=when, players=players)
    if not game_date:
        document["scan"].pop("game_date")
    ScanImporter(db).import_payload(save.id, ScanPayload.model_validate(document))
    db.commit()


def _instance_id(db, save: FmSave, name: str) -> int:
    return db.scalar(
        select(PlayerInstance.id)
        .join(Player, Player.id == PlayerInstance.player_id)
        .where(PlayerInstance.fm_save_id == save.id, Player.full_name == name)
    )


def test_development_board_is_isolated_between_saves(db, save) -> None:
    """两个存档里同名球员的成长各自计算，不合并、不串档。"""
    other = FmSave(user_id=save.user_id, name="另一个存档", game_version="27.0", game_build="test", is_active=False)
    db.add(other)
    db.commit()

    _import(db, save, "iso-a1", datetime(2026, 7, 1, 9, tzinfo=timezone.utc), [player_row("X", "Same Name", ca=100, age=20)])
    _import(db, save, "iso-a2", datetime(2026, 8, 1, 9, tzinfo=timezone.utc), [player_row("X", "Same Name", ca=110, age=20)])
    _import(db, other, "iso-b1", datetime(2026, 7, 1, 9, tzinfo=timezone.utc), [player_row("X", "Same Name", ca=100, age=20)])
    _import(db, other, "iso-b2", datetime(2026, 8, 1, 9, tzinfo=timezone.utc), [player_row("X", "Same Name", ca=103, age=20)])
    build_canonicals(db, save.id, dry_run=False)
    build_canonicals(db, other.id, dry_run=False)

    board_a = development_board(db, save.id, limit=10, min_age=23)
    board_b = development_board(db, other.id, limit=10, min_age=23)
    assert board_a["total"] == 1
    assert board_b["total"] == 1
    assert board_a["items"][0]["ca_delta"] == 10
    assert board_b["items"][0]["ca_delta"] == 3
    # 同名不是同一个实例：两个存档各自持有一个 player_instance。
    assert db.scalar(select(func.count()).select_from(PlayerInstance)) == 2


def test_timeline_falls_back_to_observed_at_when_game_date_missing(db, save) -> None:
    """没有 game_date 的快照用 observed_at 的日期作为时间轴日期，不伪造游戏日期。"""
    _import(db, save, "fb-1", datetime(2026, 9, 1, 9, tzinfo=timezone.utc), [player_row("F", "Fallback Player", ca=100)], game_date=False)
    _import(db, save, "fb-2", datetime(2026, 10, 1, 9, tzinfo=timezone.utc), [player_row("F", "Fallback Player", ca=105)], game_date=False)

    profile = growth_profile(db, _instance_id(db, save, "Fallback Player"))
    assert [point["date"] for point in profile["points"]] == ["2026-09-01", "2026-10-01"]
    assert profile["rates"]["overall_per_month"] == 5.0
    assert profile["canonicalization"]["legacy_mode"] is True


def test_same_day_rescans_are_one_observation(db, save) -> None:
    """同一游戏日两次扫描不是两个成长点：不产生速率，也不让球员进入成长榜单。"""
    same_day = datetime(2026, 7, 1, 9, tzinfo=timezone.utc)
    later_same_day = datetime(2026, 7, 1, 20, tzinfo=timezone.utc)
    _import(db, save, "same-1", same_day, [player_row("S", "Same Day", ca=100, age=20)])
    _import(db, save, "same-2", later_same_day, [player_row("S", "Same Day", ca=105, age=20)])

    profile = growth_profile(db, _instance_id(db, save, "Same Day"))
    assert len(profile["points"]) == 2
    assert profile["rates"]["intervals"][0]["months"] == 0
    assert profile["rates"]["intervals"][0]["per_month"] is None
    assert profile["rates"]["overall_per_month"] is None

    # 没有任何 canonical 行时走 legacy 回退；只有一个独立游戏日，因此不成榜。
    board = development_board(db, save.id, limit=10, min_age=None)
    assert board["total"] == 0


def test_u21_high_pa_rule_autofollows_once(db, save) -> None:
    """青训新星识别：U21 且 PA>=150 自动关注，其他人不关注，重复刷新不重复添加。"""
    _import(
        db,
        save,
        "u21-1",
        datetime(2026, 11, 1, 9, tzinfo=timezone.utc),
        [
            player_row("Y1", "Young Star", ca=120, pa=160, age=20),
            player_row("Y2", "Young Low PA", ca=100, pa=120, age=20),
            player_row("Y3", "Old High PA", ca=140, pa=165, age=26),
        ],
    )

    first = watchlist.refresh(db, save.user_id, save.id)
    db.commit()
    assert first["created"] == 1
    assert first["alerts"] == 0

    second = watchlist.refresh(db, save.user_id, save.id)
    db.commit()
    assert second["created"] == 0

    items = list(db.scalars(select(WatchlistItem)))
    assert len(items) == 1
    assert items[0].player_instance_id == _instance_id(db, save, "Young Star")
    assert items[0].source == "rule"
