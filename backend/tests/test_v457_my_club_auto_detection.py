"""V4.5.7：读取器自动识别经理/本队后，导入必须自动落库本队与阵容归属。

这里的输入模拟读取器真实报文（``clubs[].is_user_club`` 由 meta.myClub 得出，
``team_type`` 由 teamType 代码映射），不手工调用 /squad/club 选择俱乐部。
"""

from __future__ import annotations

from datetime import datetime, timezone

from app.analytics.squad import roster, senior_assignment_ids
from app.ingestion.adapters.fmscout import convert_document
from app.models import Club, FmSave, PlayerInstance, SquadAssignment

from tests.helpers import club_row, import_document, player_row, scan_document


def _club(db, name: str) -> Club:
    return db.query(Club).filter(Club.name == name).one()


def test_non_latin_club_names_stay_distinct_and_mark_user_club():
    """中文俱乐部名必须生成不同 UID，并把 meta.myClub 标成本队（旧逻辑会全部压成 fs-unknown）。"""
    document = {
        "meta": {"generated": "2026-12-04T14:33:43", "game": "FM27", "gameVersion": "27.1.1",
                 "myClub": "埃弗顿足球俱乐部", "manager": "kun hu"},
        "players": [
            {"id": 1, "name": "A", "club": "埃弗顿足球俱乐部", "ca": 150, "pa": 160, "attrs": {}},
            {"id": 2, "name": "B", "club": "维尼亚德尔马埃弗顿", "ca": 140, "pa": 155, "attrs": {}},
        ],
        "staff": [],
    }

    payload, report = convert_document(document)

    names = {club["name"]: club for club in payload["clubs"]}
    assert set(names) == {"埃弗顿足球俱乐部", "维尼亚德尔马埃弗顿"}
    assert len({club["uid"] for club in payload["clubs"]}) == 2
    assert names["埃弗顿足球俱乐部"]["is_user_club"] is True
    assert names["维尼亚德尔马埃弗顿"]["is_user_club"] is False
    assert report.user_club == "埃弗顿足球俱乐部"


def test_reader_scan_sets_user_club_without_manual_selection(db, save):
    """报文中标为 is_user_club 的俱乐部应直接成为当前存档本队。"""
    name = "埃弗顿足球俱乐部"
    document = scan_document(
        players=[player_row("P1", "James Tarkowski", club_uid="C1")],
        clubs=[club_row("C1", name, user_club=True), club_row("C2", "曼城")],
    )

    import_document(db, document)

    saved = db.query(FmSave).one()
    assert saved.user_club_id == _club(db, name).id
    assert saved.user_club_source == "payload_clubs"


def test_team_type_creates_squad_assignments_by_tier(db, save):
    """一线队/预备队/青年队按 team_type 写入 SquadAssignment，未给梯队的不写。"""
    document = scan_document(
        players=[
            player_row("P1", "一线队球员", club_uid="C1", team_type="senior", team_type_code=0),
            player_row("P2", "预备队球员", club_uid="C1", team_type="reserve", team_type_code=5),
            player_row("P3", "青年队球员", club_uid="C1", team_type="youth", team_type_code=12),
            player_row("P4", "无梯队球员", club_uid="C1"),
        ]
    )

    outcome = import_document(db, document)

    assert outcome.assignments_created == 3
    rows = {row.player_instance_id: row for row in db.query(SquadAssignment).all()}
    by_name = {db.get(PlayerInstance, pid).save_local_uid: row for pid, row in rows.items()}
    assert by_name["P1"].squad_type == "senior"
    assert by_name["P2"].squad_type == "reserve"
    assert by_name["P3"].squad_type == "youth"
    assert "P4" not in by_name
    assert all(row.source == "fm27_live_reader" for row in rows.values())


def test_squad_assignment_is_idempotent_across_scans(db, save):
    """同一球员在新扫描里更新梯队时只更新一行，不会产生重复阵容归属。"""
    first = scan_document(
        scan_id="scan-1",
        players=[player_row("P1", "球员", club_uid="C1", team_type="senior", team_type_code=0)],
    )
    import_document(db, first)

    second = scan_document(
        scan_id="scan-2",
        when=datetime(2026, 11, 2, 12, tzinfo=timezone.utc),
        players=[player_row("P1", "球员", club_uid="C1", team_type="youth", team_type_code=12)],
    )
    outcome = import_document(db, second)

    assert outcome.assignments_updated == 1
    rows = db.query(SquadAssignment).all()
    assert len(rows) == 1
    assert rows[0].squad_type == "youth"


def test_roster_counts_only_senior_when_assignments_exist(db, save):
    """有阵容归属时，一线队名单只算 senior；青年队/预备队不混入一线队人数。"""
    document = scan_document(
        players=[
            player_row("P1", "Senior", club_uid="C1", team_type="senior", team_type_code=0),
            player_row("P2", "Reserve", club_uid="C1", team_type="reserve", team_type_code=5),
            player_row("P3", "Youth", club_uid="C1", team_type="youth", team_type_code=12),
        ]
    )
    import_document(db, document)

    saved = db.query(FmSave).one()
    club = db.query(Club).filter(Club.name == "Northbridge United").one()
    senior = senior_assignment_ids(db, saved.id, club.id)
    assert senior is not None
    assert len(roster(db, saved.id)) == 1
    assert roster(db, saved.id)[0].instance_id in senior


def test_roster_falls_back_when_no_assignments(db, save):
    """没有阵容归属数据的旧存档仍按俱乐部球员计算，不能变成空阵容。"""
    document = scan_document(
        players=[
            player_row("P1", "A", club_uid="C1"),
            player_row("P2", "B", club_uid="C1"),
        ]
    )
    import_document(db, document)

    saved = db.query(FmSave).one()
    club = db.query(Club).filter(Club.name == "Northbridge United").one()
    assert senior_assignment_ids(db, saved.id, club.id) is None
    assert len(roster(db, saved.id)) == 2


def test_player_without_club_never_gets_squad_assignment(db, save):
    """没有俱乐部的球员即使带 team_type，也不能凭空写入阵容归属。"""
    document = scan_document(
        players=[player_row("P1", "自由球员", club_uid=None, team_type="senior", team_type_code=0)]
    )

    outcome = import_document(db, document)

    assert outcome.assignments_created == 0
    assert db.query(SquadAssignment).count() == 0
