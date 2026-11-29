"""V4.2.9 官方中文名：离线词典、列表字段与中文搜索。"""

from __future__ import annotations

from app.localization import resolve_player_name_zh

from tests.helpers import import_document, player_row, scan_document


def test_dictionary_resolves_game_rendered_names():
    assert resolve_player_name_zh("Bobby Thomas") == "波比·托马斯"
    assert resolve_player_name_zh("Ethan Pinnock") == "埃腾·平诺克"
    assert resolve_player_name_zh("Liam Kitching") == "连姆·基钦"
    assert resolve_player_name_zh("Carl Rushworth") == "卡尔·拉什沃斯"


def test_dictionary_uses_save_render_cache():
    # 仅出现在存档姓名缓存中的译名（录制文件未覆盖）。
    assert resolve_player_name_zh("Julian Eitschberger") == "尤利安·艾茨贝格"
    assert resolve_player_name_zh("Niklas Kolbe") == "尼克拉斯·库尔贝"


def test_dictionary_never_invents_translation():
    assert resolve_player_name_zh("Mario Bianchi") is None
    assert resolve_player_name_zh("") is None
    assert resolve_player_name_zh(None) is None


def _seed(db) -> None:
    import_document(
        db,
        scan_document(
            players=[
                player_row("P1", "Bobby Thomas", ca=140, pa=150, club_uid="C1"),
                player_row("P2", "Mario Bianchi", ca=120, pa=140, club_uid="C1"),
            ]
        ),
    )


def test_player_list_exposes_chinese_name(client, db, save):
    _seed(db)
    body = client.get(f"/api/v1/players?save_id={save.id}&limit=50").json()
    names = {item["name"]: item.get("name_zh") for item in body["items"]}
    assert names["Bobby Thomas"] == "波比·托马斯"
    assert names["Mario Bianchi"] is None


def test_chinese_query_matches_localized_name(client, db, save):
    _seed(db)
    body = client.get(f"/api/v1/players?save_id={save.id}&query=%E6%B3%A2%E6%AF%94").json()
    assert [item["name"] for item in body["items"]] == ["Bobby Thomas"]
    body = client.get(f"/api/v1/players?save_id={save.id}&query=%E6%89%98%E9%A9%AC%E6%96%AF").json()
    assert [item["name"] for item in body["items"]] == ["Bobby Thomas"]
