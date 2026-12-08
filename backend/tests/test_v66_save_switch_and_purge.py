"""V6.6：存档切换写回、单一活动存档与安全删除（任务书 §7 / §11.5）。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models import Club, FmSave, PlayerInstance, PlayerSnapshot, Transfer
from tests.helpers import club_row, import_document, player_row, scan_document, transfer_row


def _second_save(db, user_id: int) -> FmSave:
    record = FmSave(
        user_id=user_id,
        name="第二存档",
        game_version="27.0",
        game_build="test",
        is_active=True,
    )
    db.add(record)
    db.commit()
    return record


def test_activate_save_keeps_exactly_one_active(db, client, save):
    second = _second_save(db, save.user_id)

    response = client.post(f"/api/v1/saves/{second.id}/activate")
    assert response.status_code == 200
    db.refresh(save)
    db.refresh(second)
    assert second.is_active is True
    assert save.is_active is False

    response = client.post(f"/api/v1/saves/{save.id}/activate")
    assert response.status_code == 200
    db.refresh(save)
    db.refresh(second)
    assert save.is_active is True
    assert second.is_active is False


def test_delete_preview_and_purge_only_touch_target_save(db, client, save):
    document = scan_document(
        players=[player_row("P1", "Purge Me", club_uid="C1")],
        transfers=[transfer_row("T1", "P1", "Purge Me", 3_300, club_from="C2", club_to="C1")],
        clubs=[club_row("C1", "Northbridge United", user_club=True), club_row("C2", "Kingsport City")],
    )
    import_document(db, document)
    second = _second_save(db, save.user_id)
    client.post(f"/api/v1/saves/{second.id}/activate")

    preview = client.get(f"/api/v1/saves/{save.id}/delete-preview").json()
    assert preview["scope"]["players"] >= 1
    assert preview["scope"]["snapshots"] >= 1
    assert preview["scope"]["transfers"] >= 1
    assert preview["scope"]["deletes_fm27_save_file"] is False

    response = client.delete(f"/api/v1/saves/{save.id}")
    assert response.status_code == 200
    body = response.json()
    assert body["deleted"].get("player_instances", 0) >= 1
    # 扫描副本目录（若存在）必须位于应用数据目录内，且返回清理结果。
    assert "files" in body
    assert f"/raw/{save.id}" in body["files"]["path"].replace("\\", "/")

    assert db.get(FmSave, save.id) is None
    assert db.get(FmSave, second.id) is not None
    assert db.query(PlayerInstance).filter(PlayerInstance.fm_save_id == save.id).count() == 0
    assert (
        db.query(PlayerSnapshot)
        .filter(PlayerSnapshot.player_instance_id.in_(
            db.query(PlayerInstance.id).filter(PlayerInstance.fm_save_id == save.id)
        ))
        .count()
        == 0
    )
    assert db.query(Transfer).filter(Transfer.fm_save_id == save.id).count() == 0
    assert db.query(Club).filter(Club.fm_save_id == save.id).count() == 0


def test_active_save_cannot_be_deleted_and_double_delete_is_404(db, client, save):
    response = client.delete(f"/api/v1/saves/{save.id}")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "save_active"

    second = _second_save(db, save.user_id)
    client.post(f"/api/v1/saves/{second.id}/activate")
    assert client.delete(f"/api/v1/saves/{save.id}").status_code == 200
    assert client.delete(f"/api/v1/saves/{save.id}").status_code == 404


def test_stale_duplicate_active_saves_resolve_to_latest(db, client, save):
    """旧版本可能留下多条 is_active；bootstrap 必须选择最近更新的那条。"""
    save.updated_at = datetime.now(timezone.utc) - timedelta(days=1)
    second = _second_save(db, save.user_id)
    second.updated_at = datetime.now(timezone.utc)
    db.commit()

    bootstrap = client.get("/api/v1/meta/bootstrap").json()
    assert bootstrap["active_save_id"] == second.id
