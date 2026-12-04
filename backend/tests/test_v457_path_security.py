"""V4.5.7 P0：存档路径安全回归测试。

覆盖任务书要求的 10 类场景：合法存档、不存在、非绑定、任意系统文件、
``..`` 穿越、符号链接越权、目录、不可读、存档切换旧路径、跨用户隔离；
并验证错误信息不泄露服务器完整路径、API 忽略客户端传入的 ``save_path``。
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from app.services import save_path_guard
from app.services.save_path_guard import (
    SavePathSecurityError,
    resolve_active_save_path,
    validate_save_path,
)


def _save_file(directory: Path, name: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.fm"
    path.write_bytes(b"FM27-SAVE-TEST")
    return path


def _make_directory_link(link: Path, target: Path) -> bool:
    """在 Windows 上优先创建 junction（普通用户可用），否则尝试 symlink。"""
    try:
        os.symlink(target, link, target_is_directory=True)
        return True
    except (OSError, NotImplementedError):
        pass
    try:
        completed = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(target)],
            capture_output=True,
            timeout=15,
        )
        return completed.returncode == 0 and link.exists()
    except (OSError, subprocess.SubprocessError):
        return False


def test_valid_bound_save_is_allowed(tmp_path: Path) -> None:
    path = _save_file(tmp_path, "current-save")
    resolved = validate_save_path(
        path, allowed_roots=[tmp_path], expected_name="current-save"
    )
    assert resolved == path.resolve()


def test_missing_save_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(SavePathSecurityError) as info:
        validate_save_path(
            tmp_path / "absent.fm", allowed_roots=[tmp_path], expected_name="absent"
        )
    assert info.value.code == "save_path_not_found"


def test_non_bound_save_is_rejected(tmp_path: Path) -> None:
    other = _save_file(tmp_path, "other-save")
    with pytest.raises(SavePathSecurityError) as info:
        validate_save_path(other, allowed_roots=[tmp_path], expected_name="current-save")
    assert info.value.code == "save_identity_mismatch"


def test_arbitrary_system_file_is_rejected(tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    outside = _save_file(tmp_path / "elsewhere", "secret")
    with pytest.raises(SavePathSecurityError) as info:
        validate_save_path(outside, allowed_roots=[allowed], expected_name="secret")
    assert info.value.code == "save_path_outside_allowed"
    # 错误文案不得泄露服务器路径
    assert str(outside) not in info.value.public_message
    assert str(tmp_path) not in info.value.public_message


def test_path_traversal_is_rejected(tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    traversal = Path(f"{allowed}{os.sep}..{os.sep}escape.fm")
    with pytest.raises(SavePathSecurityError) as info:
        validate_save_path(traversal, allowed_roots=[allowed], expected_name="escape")
    assert info.value.code == "save_path_traversal"


def test_symlink_escape_is_rejected(tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    target = tmp_path / "outside"
    target.mkdir()
    _save_file(target, "secret")
    link = allowed / "linked"
    if not _make_directory_link(link, target):
        pytest.skip("当前环境不允许创建符号链接/目录联接")
    with pytest.raises(SavePathSecurityError) as info:
        validate_save_path(link / "secret.fm", allowed_roots=[allowed], expected_name="secret")
    assert info.value.code in {"save_path_symlink", "save_path_outside_allowed"}


def test_directory_is_rejected(tmp_path: Path) -> None:
    folder = tmp_path / "folder.fm"
    folder.mkdir()
    with pytest.raises(SavePathSecurityError) as info:
        validate_save_path(folder, allowed_roots=[tmp_path], expected_name="folder")
    assert info.value.code == "save_path_is_directory"


def test_unreadable_file_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _save_file(tmp_path, "locked")
    monkeypatch.setattr(save_path_guard.os, "access", lambda *args, **kwargs: False)
    with pytest.raises(SavePathSecurityError) as info:
        validate_save_path(path, allowed_roots=[tmp_path], expected_name="locked")
    assert info.value.code == "save_path_unreadable"


def test_save_switch_old_path_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = _save_file(tmp_path, "old-save")
    monkeypatch.setenv("SCOUTMIND_ACTIVE_SAVE", str(old))
    monkeypatch.setenv("SCOUTMIND_SAVE_DIRS", str(tmp_path))
    monkeypatch.setenv("SCOUTMIND_FM_SAVE_DIR", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "no-local"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("OneDrive", "")

    class _Save:
        name = "current-save"

    with pytest.raises(SavePathSecurityError) as info:
        resolve_active_save_path(_Save(), allowed_roots=[tmp_path])
    assert info.value.code in {"save_identity_mismatch", "save_path_unavailable"}
    assert str(old) not in info.value.public_message


def test_cross_user_save_is_rejected(tmp_path: Path) -> None:
    foreign = _save_file(tmp_path, "another-user")
    with pytest.raises(SavePathSecurityError) as info:
        validate_save_path(foreign, allowed_roots=[tmp_path], expected_name="current-save")
    assert info.value.code == "save_identity_mismatch"


def test_api_ignores_client_save_path_and_hides_server_path(
    client, save, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """API 不接受客户端路径：只使用绑定存档，错误不回显服务器路径。"""
    bound = _save_file(tmp_path, save.name)
    monkeypatch.setenv("SCOUTMIND_ACTIVE_SAVE", str(bound))
    monkeypatch.setenv("SCOUTMIND_SAVE_DIRS", str(tmp_path))
    monkeypatch.setenv("SCOUTMIND_FM_SAVE_DIR", str(tmp_path))

    captured: dict[str, object] = {}

    def _fake_audit(db, save_id, *, save_path=None, include_source_layers=False):
        captured["save_id"] = save_id
        captured["save_path"] = save_path
        return {"ok": True, "save_path": save_path}

    monkeypatch.setattr(
        "app.services.ledger_coverage.audit_ledger", _fake_audit, raising=True
    )

    response = client.get(
        "/api/v1/intelligence/ledger-coverage",
        params={"save_path": "C:/Windows/System32/drivers/etc/hosts"},
    )
    assert response.status_code == 200
    assert captured["save_path"] == str(bound.resolve())

    # 绑定路径不可用时返回安全错误，且不泄露服务器路径。
    empty = tmp_path / "empty-discovery"
    empty.mkdir(exist_ok=True)
    monkeypatch.setenv("SCOUTMIND_ACTIVE_SAVE", str(tmp_path / "gone.fm"))
    monkeypatch.setenv("SCOUTMIND_FM_SAVE_DIR", str(empty))
    failed = client.get(
        "/api/v1/intelligence/ledger-coverage",
        params={"save_path": "C:/Windows/System32/drivers/etc/hosts"},
    )
    assert failed.status_code == 403
    body = failed.text
    assert "C:/Windows" not in body and "C:\\\\Windows" not in body
    assert str(tmp_path) not in body
