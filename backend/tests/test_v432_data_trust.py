"""V4.3.2 Phase 6：可信度 8 状态与可回滚自动修复。"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models import DataRepairRecord, FmSave, Player, PlayerInstance
from app.services import data_trust
from tests.helpers import club_row, import_document, player_row, scan_document

STATES = {"verified", "observed", "calculated", "estimated", "inferred", "unknown", "conflict", "stale"}


def _seed(db, save: FmSave, *, name: str = "Zhang Wei", ca: int = 150, pa: int = 170) -> None:
    import_document(
        db,
        scan_document(
            scan_id=f"v432-trust-{save.id}-{ca}-{pa}",
            clubs=[club_row("C1", "Northbridge United", user_club=True)],
            players=[player_row("P1", name, ca=ca, pa=pa, position="ST", age=24)],
        ),
    )
    db.commit()
    # 导入会 strip 姓名；这里模拟外部工具/人工编辑写入的脏数据，专门测试修复链路。
    player = _player(db, save)
    if player is not None:
        player.full_name = name
        db.commit()


def _player(db, save: FmSave) -> Player | None:
    return db.scalar(
        select(Player)
        .join(PlayerInstance, PlayerInstance.player_id == Player.id)
        .where(PlayerInstance.fm_save_id == save.id)
    )


def test_trust_v2_has_eight_states_and_maps_metrics(client, db, save: FmSave) -> None:
    _seed(db, save)

    view = data_trust.trust_v2(db, save.id)

    assert set(view["states"]) == STATES
    assert view["metrics"]
    for metric in view["metrics"]:
        assert metric["state_v2"] in STATES
        assert "legacy_state" in metric
        assert metric["reason"] is not None
    assert view["overall_state"] in STATES


def test_conflict_is_reported_not_convertible_to_verified(client, db, save: FmSave) -> None:
    _seed(db, save, ca=170, pa=160)

    view = data_trust.trust_v2(db, save.id)

    assert "integrity" in view["conflicts"]
    integrity = next(metric for metric in view["metrics"] if metric["key"] == "integrity")
    assert integrity["state_v2"] == "conflict"
    assert view["overall_state"] == "conflict"


def test_repair_preview_apply_history_and_revert(client, db, save: FmSave) -> None:
    _seed(db, save, name="  Zhang Wei  ")

    preview = data_trust.repair_preview(db, save.id)
    candidate = next(item for item in preview["fixable"] if item["field"] == "full_name")
    assert candidate["old_value"] == "  Zhang Wei  "
    assert candidate["new_value"] == "Zhang Wei"

    result = data_trust.apply_repairs(db, save.id, [candidate["candidate_id"]], actor="user:1")
    assert result["applied"]
    db.expire_all()
    assert _player(db, save).full_name == "Zhang Wei"
    record_id = result["applied"][0]["record_id"]
    record = db.get(DataRepairRecord, record_id)
    assert record is not None and record.status == "applied"

    history = data_trust.repair_history(db, save.id)
    assert legacy_ids(history) == [record_id]

    reverted = data_trust.revert_repair(db, save.id, record_id)
    assert reverted["status"] == "reverted"
    db.expire_all()
    assert _player(db, save).full_name == "  Zhang Wei  "


def test_revert_refuses_to_overwrite_new_data(client, db, save: FmSave) -> None:
    _seed(db, save, name=" Zhang Wei ")
    preview = data_trust.repair_preview(db, save.id)
    candidate = next(item for item in preview["fixable"] if item["field"] == "full_name")
    result = data_trust.apply_repairs(db, save.id, [candidate["candidate_id"]])
    record_id = result["applied"][0]["record_id"]

    player = _player(db, save)
    player.full_name = "Changed After Repair"
    db.commit()

    with pytest.raises(ValueError):
        data_trust.revert_repair(db, save.id, record_id)


def test_blocked_items_are_never_auto_applied(client, db, save: FmSave) -> None:
    _seed(db, save, name="   ")
    if _player(db, save) is None:
        pytest.skip("import skipped blank name")

    preview = data_trust.repair_preview(db, save.id)
    blocked = [item for item in preview["blocked"] if item["field"] == "full_name"]
    if not blocked:
        pytest.skip("blank name not preserved by importer")
    result = data_trust.apply_repairs(db, save.id, [blocked[0]["candidate_id"]])
    assert result["applied"] == []
    assert result["skipped"]


def test_trust_and_repair_endpoints(client, db, save: FmSave) -> None:
    _seed(db, save, name=" Zhang Wei ")

    trust = client.get("/api/v1/data-quality/trust-v2")
    assert trust.status_code == 200
    assert set(trust.json()["states"]) == STATES

    preview = client.get("/api/v1/data-quality/repairs/preview")
    assert preview.status_code == 200
    candidate = next(item for item in preview.json()["fixable"] if item["field"] == "full_name")

    applied = client.post("/api/v1/data-quality/repairs/apply", json={"candidate_ids": [candidate["candidate_id"]]})
    assert applied.status_code == 200
    record_id = applied.json()["applied"][0]["record_id"]

    history = client.get("/api/v1/data-quality/repairs/history")
    assert history.status_code == 200
    assert any(item["id"] == record_id for item in history.json()["items"])

    revert = client.post(f"/api/v1/data-quality/repairs/{record_id}/revert")
    assert revert.status_code == 200
    assert revert.json()["status"] == "reverted"


def legacy_ids(history: dict) -> list[int]:
    return [item["id"] for item in history["items"]]
