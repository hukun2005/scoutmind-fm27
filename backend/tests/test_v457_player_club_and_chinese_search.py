"""V4.5.7：球员当前俱乐部、租借关系与统一搜索。

覆盖任务书 §7（当前俱乐部/租借/自由球员）与 §11.3（中文名/英文名/ID/俱乐部搜索）。
所有断言只使用读取器报文里真实存在的字段（ownerClub → ownership），不猜测租借。
"""

from __future__ import annotations

from app.analytics.players import PlayerFilter, list_players, player_profile
from app.analytics.squad import squad_composition, squad_overview
from app.models import Club, LoanRecord, PlayerInstance, SquadAssignment

from tests.helpers import club_row, import_document, player_row, scan_document


def _instance_id(db, save_id: int, uid: str) -> int:
    return (
        db.query(PlayerInstance)
        .filter(PlayerInstance.fm_save_id == save_id, PlayerInstance.save_local_uid == uid)
        .one()
        .id
    )


def test_loaned_in_player_shows_current_and_registered_club(db, save):
    """租借加盟本队：当前效力=本队，注册归属=母俱乐部，状态 on_loan，并计入本队阵容。"""
    document = scan_document(
        players=[
            player_row(
                "P1",
                "Jordan Pickford",
                club_uid="C1",
                team_type="senior",
                ownership={"parent_club_uid": "C2", "loan_club_uid": "C1"},
            ),
        ]
    )
    import_document(db, document)

    rows = list_players(db, save.id, PlayerFilter(query="Pickford"), limit=10)["items"]
    assert len(rows) == 1
    row = rows[0]
    assert row["current_club"] == "Northbridge United"
    assert row["registered_club"] == "Kingsport City"
    assert row["loan_status"] == "on_loan"
    # 官方中文名来自离线游戏词典；英文原名始终保留。
    assert row["name"] == "Jordan Pickford"
    assert row["name_zh"] == "乔丹·皮克福德"

    assignment = db.query(SquadAssignment).one()
    assert assignment.loan_status == "loaned_in"
    # 租借加盟的球员必须计入本队可用阵容（一线队人数 + 单独标注的租入名单）。
    composition = squad_composition(
        db, save.id, db.query(Club).filter(Club.name == "Northbridge United").one()
    )
    assert composition["counts"]["loaned_in"] == 1
    assert squad_overview(db, save.id)["squad_size"] == 1


def test_loaned_out_player_is_not_counted_in_first_team(db, save):
    """外租球员：阵容归属在租借目的俱乐部，本队一线队人数不包含他，单独列在 loans_out。"""
    document = scan_document(
        players=[
            player_row(
                "P1",
                "Reuben Gokah",
                club_uid="C2",
                team_type="senior",
                ownership={"parent_club_uid": "C1", "loan_club_uid": "C2"},
            ),
        ]
    )
    import_document(db, document)

    overview = squad_overview(db, save.id)
    assert overview["squad_size"] == 0
    assert overview["composition"]["counts"]["senior"] == 0
    assert [item["name"] for item in overview["loans_out"]] == ["Reuben Gokah"]

    record = db.query(LoanRecord).one()
    assert record.parent_club_name == "Northbridge United"
    assert record.loan_club_name == "Kingsport City"


def test_free_agent_requires_no_club_and_no_contract_evidence(db, save):
    """无俱乐部且无工资/合同证据才显示自由球员；有合同证据时保持待验证。"""
    document = scan_document(
        players=[
            player_row("P1", "Free Agent", club_uid=None, wage=0, contract_end=None),
            player_row("P2", "Contracted Unknown", club_uid=None, wage=40_000, contract_end="2029-06-30"),
        ]
    )
    import_document(db, document)

    row = list_players(db, save.id, PlayerFilter(query="Free Agent"), limit=10)["items"][0]
    assert row["current_club"] is None
    assert row["registered_club"] is None
    assert row["loan_status"] == "free_agent"

    unknown = list_players(db, save.id, PlayerFilter(query="Contracted Unknown"), limit=10)["items"][0]
    assert unknown["current_club"] is None
    assert unknown["loan_status"] == "unknown"
    assert db.query(LoanRecord).count() == 0


def test_search_matches_chinese_name_english_name_id_and_club(db, save):
    """同一球员用中文名、英文名、存档 ID 或俱乐部名搜索都命中同一条记录。"""
    document = scan_document(
        players=[
            player_row("9001", "Jordan Pickford", club_uid="C1"),
            player_row("9002", "Someone Else", club_uid="C2"),
        ]
    )
    import_document(db, document)

    def ids(query: str) -> list[int]:
        return [item["instance_id"] for item in list_players(db, save.id, PlayerFilter(query=query), limit=10)["items"]]

    expected = [_instance_id(db, save.id, "9001")]
    assert ids("皮克福德") == expected
    assert ids("Pickford") == expected
    assert ids("9001") == expected
    assert ids("Northbridge United") == expected


def test_player_detail_exposes_club_relation_fields(db, save):
    """球员详情复用同一套当前俱乐部/注册归属/租借字段。"""
    document = scan_document(
        players=[
            player_row(
                "P1",
                "Jordan Pickford",
                club_uid="C1",
                ownership={"parent_club_uid": "C2", "loan_club_uid": "C1"},
            )
        ]
    )
    import_document(db, document)

    profile = player_profile(db, _instance_id(db, save.id, "P1"))
    summary = profile["summary"]
    assert summary["current_club"] == "Northbridge United"
    assert summary["registered_club"] == "Kingsport City"
    assert summary["loan_status"] == "on_loan"
    assert summary["name_zh"] == "乔丹·皮克福德"
