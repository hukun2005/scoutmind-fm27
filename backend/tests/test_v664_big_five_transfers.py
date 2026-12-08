"""V6.6.4：转会列表按五大联赛优先排序。"""

from __future__ import annotations

from app.clubs.league_tiers import is_big_five_league
from tests.helpers import club_row, import_document, player_row, scan_document, transfer_row


def test_is_big_five_league_matches_localized_names():
    assert is_big_five_league("英格兰超级联赛")
    assert is_big_five_league("西班牙足球甲级联赛")
    assert is_big_five_league("意大利足球甲级联赛")
    assert is_big_five_league("德国足球甲级联赛")
    assert is_big_five_league("法国足球甲级联赛")
    assert is_big_five_league("Premier League")
    assert not is_big_five_league("英格兰天空博彩冠军联赛")
    assert not is_big_five_league("西班牙足球乙级联赛")
    assert not is_big_five_league("荷兰足球甲级联赛")
    assert not is_big_five_league(None)


def _seed(db) -> None:
    clubs = [
        club_row("C1", "Big Club", league="英格兰超级联赛"),
        club_row("C2", "Small Club", league="荷兰足球甲级联赛"),
        club_row("C3", "Other Club", league="比利时甲级联赛"),
    ]
    players = [player_row("P1", "One"), player_row("P2", "Two")]
    transfers = [
        # 非五大联赛，日期更新
        transfer_row("T1", "P1", "One", fee=1_000_000, when="2026-07-05", club_from="C3", club_to="C2"),
        # 五大联赛，日期更旧
        transfer_row("T2", "P2", "Two", fee=1_000_000, when="2026-07-01", club_from="C3", club_to="C1"),
    ]
    import_document(db, scan_document(players=players, transfers=transfers, clubs=clubs))


def test_transfer_list_puts_big_five_first(client, db, save):
    _seed(db)
    body = client.get(f"/api/v1/transfers?save_id={save.id}").json()
    assert body["total"] == 2
    # 第一条必须是涉及英超俱乐部的那笔，即使它的日期更旧。
    first = body["items"][0]
    assert first["big_five"] is True
    assert first["transfer_date"] == "2026-07-01"
    assert body["items"][1]["big_five"] is False


def test_transfer_list_big_five_flag_absent_for_unknown_clubs(client, db, save):
    players = [player_row("P1", "One")]
    transfers = [transfer_row("T1", "P1", "One", fee=1_000_000, when="2026-07-05", club_from="C9", club_to="C8")]
    import_document(db, scan_document(players=players, transfers=transfers))
    body = client.get(f"/api/v1/transfers?save_id={save.id}").json()
    assert body["items"][0]["big_five"] is False
