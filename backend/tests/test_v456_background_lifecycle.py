"""V4.5.6 后台同步线程生命周期与多存档状态隔离测试。"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FmSave, PassiveSyncState, User
from app.services.passive_transfer import runtime as sync_runtime


class _FakeThread:
    def __init__(self, alive: bool) -> None:
        self._alive = alive
        self.joined = False

    def is_alive(self) -> bool:  # noqa: D401 - 模拟 Thread 接口
        return self._alive

    def join(self, timeout: float | None = None) -> None:  # noqa: ARG002
        self.joined = True


def _state(db: Session, save: FmSave, **kwargs) -> PassiveSyncState:
    row = PassiveSyncState(
        fm_save_id=save.id,
        save_scope_key=f"scope-{save.id}",
        identity_status="UNCHANGED",
        phase=kwargs.pop("phase", "RUNNING"),
        enabled=kwargs.pop("enabled", True),
        checkpoint_json="{}",
        metrics_json="{}",
        notes_json="[]",
        **kwargs,
    )
    db.add(row)
    db.commit()
    return row


def test_start_refuses_when_previous_thread_still_alive(db: Session, save: FmSave) -> None:
    rt = sync_runtime.BackgroundSyncRuntime()
    rt._thread = _FakeThread(alive=True)
    result = rt.start()
    assert result["started"] is False
    assert "尚未退出" in result["reason"]
    # 不得覆盖旧线程引用
    assert rt._thread is not None


def test_stop_timeout_keeps_thread_reference_and_stopping_phase(
    db: Session, save: FmSave
) -> None:
    _state(db, save, phase="RUNNING")
    rt = sync_runtime.BackgroundSyncRuntime()
    fake = _FakeThread(alive=True)
    rt._thread = fake
    result = rt.stop()
    assert fake.joined is True
    assert rt._thread is fake
    assert result["phase"] == "STOPPING"
    assert result["thread_alive"] is True
    # 停止超时后仍禁止重复启动
    assert rt.start()["started"] is False


def test_stop_success_clears_reference_and_disables(db: Session, save: FmSave) -> None:
    state = _state(db, save, phase="RUNNING", enabled=True)
    rt = sync_runtime.BackgroundSyncRuntime()
    rt._thread = _FakeThread(alive=False)
    result = rt.stop()
    assert rt._thread is None
    assert result["phase"] == "STOPPED"
    db.refresh(state)
    assert state.phase == "STOPPED"
    assert state.enabled is False


def test_stale_generation_cannot_write_new_state(db: Session, save: FmSave) -> None:
    state = _state(db, save, phase="RUNNING")
    rt = sync_runtime.BackgroundSyncRuntime()
    rt._generation = 5
    rt._write_phase("FAILED", "旧线程写入", 4)
    db.refresh(state)
    assert state.phase == "RUNNING"
    rt._write_phase("FAILED", "当前线程写入", 5)
    db.refresh(state)
    assert state.phase == "FAILED"


def test_status_is_bound_to_active_save_not_latest_row(db: Session) -> None:
    user = User(username="local", display_name="测试用户")
    db.add(user)
    db.commit()
    active = FmSave(
        user_id=user.id, name="当前存档", game_version="27.1", game_build="b1", is_active=True
    )
    other = FmSave(
        user_id=user.id, name="旧存档", game_version="27.1", game_build="b1", is_active=False
    )
    db.add_all([active, other])
    db.commit()
    older = _state(db, active, phase="RUNNING", enabled=True)
    newer = _state(db, other, phase="FAILED", enabled=True)
    older.updated_at = datetime(2026, 12, 1, 8, 0, 0)
    newer.updated_at = datetime(2026, 12, 3, 8, 0, 0)
    db.commit()

    payload = sync_runtime.BackgroundSyncRuntime().status()
    assert payload["state_scope"] == "save"
    assert payload["save_id"] == active.id
    assert payload["db_phase"] == "RUNNING"
    assert payload["phase"] != "FAILED"


def test_status_without_active_save_does_not_use_latest_row(db: Session) -> None:
    user = User(username="local", display_name="测试用户")
    db.add(user)
    db.commit()
    inactive = FmSave(
        user_id=user.id, name="未激活", game_version="27.1", game_build="b1", is_active=False
    )
    db.add(inactive)
    db.commit()
    _state(db, inactive, phase="FAILED", enabled=True)
    payload = sync_runtime.BackgroundSyncRuntime().status()
    assert payload["state_scope"] == "unbound"
    assert "note" in payload
    assert payload.get("db_phase") is None
