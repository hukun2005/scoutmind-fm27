"""V4.3.1：中文姓名元数据、经理身份状态机、俱乐部切换与内容指纹诊断。"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from app.clubs import ClubResolver
from app.localization import resolve_player_name_info
from app.models import Club, FmSave, SaveEvidence, SaveIdentity, TacticalProfile
from app.services.manager_career import (
    IDENTITY_CHANGED,
    IDENTITY_CONFLICT,
    IDENTITY_PENDING,
    IDENTITY_UNAVAILABLE,
    IDENTITY_VERIFIED,
    career_history,
    manager_identity_state,
    spell_is_current,
    sync_career,
    sync_career_with_context,
)
from app.services.squad_diagnostics import (
    capture_diagnostic,
    diagnosis_history,
    latest_diagnostic,
)
from app.utils import utcnow
from tests.helpers import club_row, import_document, player_row, scan_document

CLUBS = [
    club_row("C1", "Northbridge United", user_club=True),
    club_row("C2", "Kingsport City"),
]


def _import(
    db,
    save: FmSave,
    players: list[dict],
    scan_id: str = "v431-import",
    when: datetime | None = None,
) -> None:
    import_document(
        db,
        scan_document(scan_id=scan_id, clubs=CLUBS, players=players, when=when),
    )
    db.commit()


def _club(db, save: FmSave, name: str) -> Club:
    return db.query(Club).filter(Club.fm_save_id == save.id, Club.name == name).one()


# -- 中文姓名元数据 -----------------------------------------------------------------------------------------------


def test_name_info_exposes_source_and_verification() -> None:
    info = resolve_player_name_info("Bobby Thomas")
    assert info["name_original"] == "Bobby Thomas"
    assert info["name_zh"] == "波比·托马斯"
    assert info["name_language"] == "zh-CN"
    assert info["name_source"] in {"fm27_render_cache", "fm27_lang_db_components"}
    assert info["name_verified"] is True

    missing = resolve_player_name_info("Mario Bianchi")
    assert missing["name_zh"] is None
    assert missing["name_source"] is None
    assert missing["name_verified"] is False


def test_player_api_exposes_name_metadata(client, db, save: FmSave) -> None:
    _import(
        db,
        save,
        [
            player_row("P1", "Bobby Thomas", ca=140, pa=150),
            player_row("P2", "Mario Bianchi", ca=120, pa=140),
        ],
    )
    body = client.get(f"/api/v1/players?save_id={save.id}&limit=50").json()
    by_name = {item["name"]: item for item in body["items"]}
    bobby = by_name["Bobby Thomas"]
    assert bobby["name_zh"] == "波比·托马斯"
    assert bobby["name_original"] == "Bobby Thomas"
    assert bobby["name_verified"] is True
    assert bobby["name_source"]
    assert by_name["Mario Bianchi"]["name_zh"] is None
    # V4.3.6：name_verified 表示“姓名来自游戏且已核对”，不是“有中文名”。
    # 没有官方中文名时保持英文原名，但原名本身仍是已验证的游戏数据。
    assert by_name["Mario Bianchi"]["name_verified"] is True
    assert by_name["Mario Bianchi"]["name_status"] == "VERIFIED_ORIGINAL_NAME"


def test_chinese_and_english_search_return_same_identity(client, db, save: FmSave) -> None:
    _import(db, save, [player_row("P1", "Bobby Thomas", ca=140, pa=150)])
    chinese = client.get(f"/api/v1/players?save_id={save.id}&query=%E6%B3%A2%E6%AF%94").json()
    english = client.get(f"/api/v1/players?save_id={save.id}&query=Bobby").json()
    assert [item["instance_id"] for item in chinese["items"]] == [
        item["instance_id"] for item in english["items"]
    ]


def test_same_name_players_stay_distinct_and_do_not_duplicate(client, db, save: FmSave) -> None:
    _import(
        db,
        save,
        [
            player_row("P1", "Bobby Thomas", ca=140, pa=150),
            player_row("P2", "Bobby Thomas", ca=100, pa=110),
        ],
    )
    body = client.get(f"/api/v1/players?save_id={save.id}&limit=50").json()
    rows = [item for item in body["items"] if item["name"] == "Bobby Thomas"]
    assert len(rows) == 2
    assert len({item["instance_id"] for item in rows}) == 2
    assert {item["name_zh"] for item in rows} == {"波比·托马斯"}

    # 再次导入相同姓名不应产生第三条记录（身份由稳定 ID 决定，不由姓名决定）。
    _import(
        db,
        save,
        [
            player_row("P1", "Bobby Thomas", ca=140, pa=150),
            player_row("P2", "Bobby Thomas", ca=100, pa=110),
        ],
        scan_id="v431-import-2",
    )
    body = client.get(f"/api/v1/players?save_id={save.id}&limit=50").json()
    assert len([item for item in body["items"] if item["name"] == "Bobby Thomas"]) == 2


# -- 经理身份状态机 -----------------------------------------------------------------------------------------------


def test_identity_is_unavailable_without_reader_evidence(db, save: FmSave) -> None:
    _import(db, save, [player_row("P1", "Zhang Wei")])
    state = manager_identity_state(db, save.id)
    assert state["state"] == IDENTITY_UNAVAILABLE
    assert state["manager"]["verified"] is False
    assert state["blocked_reasons"]


def test_manual_manager_is_pending_not_verified(db, save: FmSave) -> None:
    _import(db, save, [player_row("P1", "Zhang Wei")])
    sync_career(db, save.id, trigger="manual", manager_name="Alex Chen")
    state = manager_identity_state(db, save.id)
    assert state["state"] == IDENTITY_PENDING
    assert state["manager"]["name"] == "Alex Chen"
    assert state["manager"]["verified"] is False


def test_reader_evidence_promotes_identity_to_verified(db, save: FmSave) -> None:
    _import(db, save, [player_row("P1", "Zhang Wei")])
    db.add(
        SaveEvidence(
            save_identity_id=1,
            fm_save_id=save.id,
            evidence_type="reader_identity",
            evidence_source="reader",
            evidence_hash="v431-manager-evidence",
            confidence="high",
            metadata_json=json.dumps({"detail": {"manager_name": "Alex Chen"}}, ensure_ascii=False),
        )
    )
    db.commit()
    sync_career(db, save.id, trigger="import")
    state = manager_identity_state(db, save.id)
    assert state["state"] == IDENTITY_VERIFIED
    assert state["manager"]["verified"] is True


def test_payload_manager_is_recorded_as_evidence_and_verifies(db, save: FmSave) -> None:
    db.add(
        SaveIdentity(
            fm_save_id=save.id,
            identity_fingerprint="v431-payload-manager-identity",
            identity_kind="unresolved",
            identity_status="unknown",
        )
    )
    db.commit()
    import_document(
        db,
        scan_document(
            scan_id="v431-payload-manager",
            clubs=CLUBS,
            players=[player_row("P1", "Zhang Wei")],
            manager={"name": "kun hu", "source": "upstream_meta", "confidence": "low"},
        ),
    )
    db.commit()

    evidence = (
        db.query(SaveEvidence)
        .filter(SaveEvidence.fm_save_id == save.id, SaveEvidence.evidence_type == "PAYLOAD_MANAGER")
        .one()
    )
    assert json.loads(evidence.metadata_json)["detail"]["manager_name"] == "kun hu"
    assert evidence.evidence_source == "payload"

    state = manager_identity_state(db, save.id)
    assert state["state"] == IDENTITY_VERIFIED
    assert state["manager"]["name"] == "kun hu"
    assert state["manager"]["verified"] is True


def test_manager_placeholder_is_not_recorded_as_evidence(db, save: FmSave) -> None:
    db.add(
        SaveIdentity(
            fm_save_id=save.id,
            identity_fingerprint="v431-manager-placeholder-identity",
            identity_kind="unresolved",
            identity_status="unknown",
        )
    )
    db.commit()
    import_document(
        db,
        scan_document(
            scan_id="v431-manager-placeholder",
            clubs=CLUBS,
            players=[player_row("P1", "Zhang Wei")],
            manager={"name": "(260273002)", "source": "upstream_meta", "confidence": "low"},
        ),
    )
    db.commit()

    assert (
        db.query(SaveEvidence)
        .filter(SaveEvidence.fm_save_id == save.id, SaveEvidence.evidence_type == "PAYLOAD_MANAGER")
        .count()
        == 0
    )
    state = manager_identity_state(db, save.id)
    assert state["state"] != IDENTITY_VERIFIED
    assert state["manager"].get("name") != "(260273002)"


def test_conflicting_manager_sources_are_not_switched(db, save: FmSave) -> None:
    _import(db, save, [player_row("P1", "Zhang Wei")])
    sync_career(db, save.id, trigger="manual", manager_name="Alex Chen")
    db.add(
        SaveEvidence(
            save_identity_id=1,
            fm_save_id=save.id,
            evidence_type="reader_identity",
            evidence_source="reader",
            evidence_hash="v431-conflict",
            confidence="high",
            metadata_json=json.dumps({"detail": {"manager_name": "Chris Wong"}}, ensure_ascii=False),
        )
    )
    db.commit()

    state = manager_identity_state(db, save.id)
    assert state["state"] == IDENTITY_CONFLICT
    assert state["conflicts"]
    assert state["manager"]["name"] == "Alex Chen"


def test_career_api_includes_identity_state(client, db, save: FmSave) -> None:
    _import(db, save, [player_row("P1", "Zhang Wei")])
    body = client.get("/api/v1/squad/career").json()
    assert body["identity"]["state"] == IDENTITY_UNAVAILABLE
    assert body["identity"]["transition"] in {"UNCHANGED", IDENTITY_CHANGED}


def test_manual_manager_source_is_recorded_as_manual(db, save: FmSave) -> None:
    _import(db, save, [player_row("P1", "Zhang Wei")])
    result = sync_career(db, save.id, trigger="manual", manager_name="Alex Chen")
    assert result["spell"]["source"] == "manual"
    state = manager_identity_state(db, save.id)
    assert state["state"] == IDENTITY_PENDING
    assert state["evidence"]["spell_source"] == "manual"


def test_stale_evidence_is_not_carried_to_the_new_club(db, save: FmSave) -> None:
    _import(db, save, [player_row("P1", "Zhang Wei")])
    c1 = _club(db, save, "Northbridge United")
    c2 = _club(db, save, "Kingsport City")
    db.add(
        SaveEvidence(
            save_identity_id=1,
            fm_save_id=save.id,
            evidence_type="reader_identity",
            evidence_source="reader",
            evidence_hash="v431-old-club-manager",
            confidence="high",
            observed_at=utcnow() - timedelta(minutes=5),
            metadata_json=json.dumps(
                {"detail": {"manager_name": "Old Club Boss", "club_uid": c1.uid}},
                ensure_ascii=False,
            ),
        )
    )
    db.commit()

    ClubResolver(db, save.id).set_user_club(c2.id, source="manual")
    db.commit()
    result = sync_career_with_context(db, save.id, trigger="club_switch", source="manual")

    assert result["action"] == "switched"
    assert result["spell"]["manager_name"] is None, "旧俱乐部经理不能继承到新俱乐部"
    state = result["identity"]
    assert state["state"] == IDENTITY_CHANGED
    assert state["transition"] == IDENTITY_CHANGED
    assert state["manager"]["name"] is None
    assert state["manager"]["verified"] is False


def test_fresh_evidence_after_switch_verifies_new_club(db, save: FmSave) -> None:
    _import(db, save, [player_row("P1", "Zhang Wei")])
    c2 = _club(db, save, "Kingsport City")
    ClubResolver(db, save.id).set_user_club(c2.id, source="manual")
    db.commit()
    sync_career_with_context(db, save.id, trigger="club_switch", source="manual")

    db.add(
        SaveEvidence(
            save_identity_id=1,
            fm_save_id=save.id,
            evidence_type="reader_identity",
            evidence_source="reader",
            evidence_hash="v431-new-club-manager",
            confidence="high",
            observed_at=utcnow() + timedelta(seconds=5),
            metadata_json=json.dumps(
                {"detail": {"manager_name": "New Club Boss", "club_uid": c2.uid}},
                ensure_ascii=False,
            ),
        )
    )
    db.commit()

    updated = sync_career(db, save.id, trigger="import")
    assert updated["action"] == "manager_updated"
    state = manager_identity_state(db, save.id)
    assert state["state"] == IDENTITY_VERIFIED
    assert state["manager"]["name"] == "New Club Boss"
    # 切换信号不能因为追加 manager_identified 事件而丢失。
    assert state["transition"] == IDENTITY_CHANGED
    assert state["switched"] is True


# -- 俱乐部切换上下文 ---------------------------------------------------------------------------------------------


def test_club_switch_rebuilds_context_and_keeps_history(db, save: FmSave) -> None:
    _import(db, save, [player_row("P1", "Zhang Wei")])
    c1 = _club(db, save, "Northbridge United")
    c2 = _club(db, save, "Kingsport City")
    first_spell_id = career_history(db, save.id)[0]["id"]

    ClubResolver(db, save.id).set_user_club(c2.id, source="manual")
    db.commit()
    result = sync_career_with_context(db, save.id, trigger="club_switch", source="manual")

    assert result["action"] == "switched"
    assert result["identity"]["transition"] == IDENTITY_CHANGED
    assert result["diagnostic"]["created"] is True
    assert result["diagnostic"]["snapshot"]["payload"]["club"]["name"] == "Kingsport City"
    assert result["diagnostic"]["snapshot"]["inputs"]["career_spell_id"] != first_spell_id
    # 旧区间保留，但不再是当前上下文。
    assert spell_is_current(db, save.id, first_spell_id) is False
    assert [item["club_name"] for item in career_history(db, save.id)] == [
        "Kingsport City",
        "Northbridge United",
    ]

    ClubResolver(db, save.id).set_user_club(c1.id, source="manual")
    db.commit()
    back = sync_career_with_context(db, save.id, trigger="club_switch", source="manual")
    assert back["spell"]["club_name"] == "Northbridge United"
    assert len(career_history(db, save.id)) == 3


# -- 持续诊断：内容指纹而非数量 -----------------------------------------------------------------------------------


def test_contract_change_without_roster_change_is_detected(db, save: FmSave) -> None:
    _import(db, save, [player_row("P1", "Zhang Wei", contract_end="2029-06-30")])
    baseline = latest_diagnostic(db, save.id)
    assert baseline is not None
    before = len(diagnosis_history(db, save.id))

    _import(
        db,
        save,
        [player_row("P1", "Zhang Wei", contract_end="2027-01-31")],
        scan_id="v431-contract",
        when=datetime(2026, 11, 2, 12, tzinfo=timezone.utc),
    )
    latest = latest_diagnostic(db, save.id)
    assert len(diagnosis_history(db, save.id)) == before + 1
    assert latest["payload"]["data_version"] != baseline["payload"]["data_version"]
    assert "contracts" in latest["payload"]["affected_modules"]
    assert "contracts" in latest["payload"]["affected_sections"]
    assert latest["payload"]["diagnostic_version"].startswith("squad-diagnostics-")


def test_wage_change_updates_financial_module(db, save: FmSave) -> None:
    _import(db, save, [player_row("P1", "Zhang Wei", wage=40_000)])
    baseline = latest_diagnostic(db, save.id)
    assert baseline is not None

    _import(
        db,
        save,
        [player_row("P1", "Zhang Wei", wage=95_000)],
        scan_id="v431-wage",
        when=datetime(2026, 11, 2, 12, tzinfo=timezone.utc),
    )
    latest = latest_diagnostic(db, save.id)
    assert latest["payload"]["data_version"] != baseline["payload"]["data_version"]
    assert "wages" in latest["payload"]["affected_modules"]
    assert "wages" in latest["payload"]["affected_sections"]


def test_tactics_weight_change_updates_tactical_fit(db, save: FmSave) -> None:
    _import(db, save, [player_row("P1", "Zhang Wei")])
    baseline = latest_diagnostic(db, save.id)
    assert baseline is not None

    profile = (
        db.query(TacticalProfile)
        .filter(TacticalProfile.fm_save_id == save.id, TacticalProfile.is_default.is_(True))
        .first()
    )
    assert profile is not None
    profile.weight_coverage = (profile.weight_coverage or 0) + 5
    db.commit()
    capture_diagnostic(db, save.id, trigger="tactics")

    latest = latest_diagnostic(db, save.id)
    assert latest["payload"]["data_version"] != baseline["payload"]["data_version"]
    assert "tactics" in latest["payload"]["affected_modules"]
    assert "tactical_fit" in latest["payload"]["affected_sections"]


def test_unchanged_roster_does_not_duplicate_diagnostic(db, save: FmSave) -> None:
    _import(db, save, [player_row("P1", "Zhang Wei")])
    before = len(diagnosis_history(db, save.id))
    capture_diagnostic(db, save.id, trigger="scheduled")
    assert len(diagnosis_history(db, save.id)) == before
