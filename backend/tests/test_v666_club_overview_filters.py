"""V6.6.6：俱乐部概览默认隐藏空俱乐部，并支持过滤与按机会排序。"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import Club, FmSave, Player, PlayerInstance, TransferOpportunity


def _club(db: Session, save: FmSave, name: str, league: str | None = None) -> Club:
    club = Club(fm_save_id=save.id, uid=f"club-{name}", name=name, league=league)
    db.add(club)
    db.commit()
    return club


def _instance(db: Session, save: FmSave, club: Club, name: str) -> PlayerInstance:
    player = Player(full_name=name, normalized_name=name.lower())
    db.add(player)
    db.flush()
    instance = PlayerInstance(player_id=player.id, fm_save_id=save.id, save_local_uid=f"uid-{name}", club_id=club.id)
    db.add(instance)
    db.commit()
    return instance


def _opportunity(db: Session, save: FmSave, instance: PlayerInstance, kind: str) -> None:
    db.add(
        TransferOpportunity(
            fm_save_id=save.id,
            player_instance_id=instance.id,
            opportunity_type=kind,
            source="test",
            active=True,
        )
    )
    db.commit()


def _seed(db: Session, save: FmSave) -> None:
    """Four clubs: two with opportunities, one with only players, one empty."""
    busy = _club(db, save, "AAA 忙俱乐部")
    idle = _club(db, save, "BBB 空俱乐部")
    players_only = _club(db, save, "CCC 仅球员")
    _club(db, save, "DDD 无球员无机会")

    first = _instance(db, save, busy, "First")
    second = _instance(db, save, busy, "Second")
    _opportunity(db, save, first, "listed")
    _opportunity(db, save, second, "contract_expiring")
    _instance(db, save, players_only, "Third")
    assert idle.id  # referenced for readability


def test_club_overview_hides_empty_and_sorts_by_opportunities(client, db, save):
    _seed(db, save)
    body = client.get(f"/api/v1/transfer-director/clubs?limit=20&save_id={save.id}").json()
    names = [item["name"] for item in body["items"]]
    assert "DDD 无球员无机会" not in names
    assert "BBB 空俱乐部" not in names
    # 机会最多的排第一，其次是只有球员的俱乐部。
    assert names[0] == "AAA 忙俱乐部"
    assert names[1] == "CCC 仅球员"
    assert body["total"] == 2


def test_club_overview_only_with_players(client, db, save):
    _seed(db, save)
    body = client.get(
        f"/api/v1/transfer-director/clubs?only_with_players=true&save_id={save.id}"
    ).json()
    names = {item["name"] for item in body["items"]}
    assert names == {"AAA 忙俱乐部", "CCC 仅球员"}


def test_club_overview_only_with_opportunities(client, db, save):
    _seed(db, save)
    body = client.get(
        f"/api/v1/transfer-director/clubs?only_with_opportunities=true&save_id={save.id}"
    ).json()
    names = {item["name"] for item in body["items"]}
    assert names == {"AAA 忙俱乐部"}


def test_club_overview_include_empty_restores_full_list(client, db, save):
    _seed(db, save)
    body = client.get(
        f"/api/v1/transfer-director/clubs?include_empty=true&limit=20&save_id={save.id}"
    ).json()
    assert body["total"] == 4

def test_club_overview_big_five_first(client, db, save):
    """五大联赛俱乐部排在最前，即使它的机会数少于非五大联赛俱乐部。"""
    busy = _club(db, save, "AAA 忙俱乐部")
    first = _instance(db, save, busy, "First")
    second = _instance(db, save, busy, "Second")
    _opportunity(db, save, first, "listed")
    _opportunity(db, save, second, "contract_expiring")
    big = _club(db, save, "ZZZ 英超俱乐部", league="英格兰超级联赛")
    _instance(db, save, big, "Big")
    body = client.get(f"/api/v1/transfer-director/clubs?limit=20&save_id={save.id}").json()
    names = [item["name"] for item in body["items"]]
    assert names[0] == "ZZZ 英超俱乐部"
    assert body["items"][0]["big_five"] is True