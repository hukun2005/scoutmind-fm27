"""V4.3.6 Phase 2：姓名来源、中文名落库与状态展示。

规则：中文名只能来自游戏自身数据（离线官方词典或读取器读到的游戏内中文名）；
没有可靠中文名时保留 NULL 并明确状态，绝不生成翻译。
"""

from __future__ import annotations

from app.localization import describe_player_name
from app.models import Player

from tests.helpers import import_document, player_row, scan_document


def _import(db, players: list[dict]) -> None:
    import_document(db, scan_document(players=players))


def _player(db, name: str) -> Player:
    return db.query(Player).filter(Player.full_name == name).one()


def test_import_stores_official_chinese_name(db):
    row = player_row("P1", "Bobby Thomas")
    row["name_status"] = "VERIFIED_GAME_NAME"
    row["name_source"] = "game_memory_name"
    _import(db, [row])

    player = _player(db, "Bobby Thomas")
    assert player.name_zh == "波比·托马斯"
    assert player.name_status == "VERIFIED_CHINESE_NAME"
    assert player.name_source in {"fm27_render_cache", "fm27_lang_db_components"}


def test_import_keeps_reader_name_status_without_chinese(db):
    row = player_row("P1", "Mario Bianchi")
    row["name_status"] = "VERIFIED_GAME_NAME"
    row["name_source"] = "game_memory_name"
    _import(db, [row])

    player = _player(db, "Mario Bianchi")
    assert player.name_zh is None
    assert player.name_status == "VERIFIED_GAME_NAME"
    assert player.name_source == "game_memory_name"


def test_import_accepts_game_chinese_name_directly(db):
    row = player_row("P1", "波比·托马斯")
    row["name_status"] = "VERIFIED_CHINESE_NAME"
    row["name_source"] = "game_memory_name"
    _import(db, [row])

    player = _player(db, "波比·托马斯")
    assert player.name_zh == "波比·托马斯"
    assert player.name_status == "VERIFIED_CHINESE_NAME"


def test_player_api_exposes_name_status(client, db, save):
    row = player_row("P1", "Bobby Thomas")
    row["name_status"] = "VERIFIED_GAME_NAME"
    row["name_source"] = "game_memory_name"
    _import(db, [row])

    body = client.get(f"/api/v1/players?save_id={save.id}&limit=50").json()
    item = next(entry for entry in body["items"] if entry["name"] == "Bobby Thomas")
    assert item["name_zh"] == "波比·托马斯"
    assert item["name_status"] == "VERIFIED_CHINESE_NAME"
    assert item["name_verified"] is True


def test_describe_player_name_never_invents_translation():
    info = describe_player_name("Mario Bianchi", name_status="VERIFIED_GAME_NAME")
    assert info["name_zh"] is None
    assert info["name_status"] == "VERIFIED_GAME_NAME"

    missing = describe_player_name(None)
    assert missing["name_zh"] is None
    assert missing["name_status"] == "NAME_UNAVAILABLE"
    assert missing["name_verified"] is False
