"""V4.2.6 D-03：一键扫描（后端调用读取器并自动导入）。"""

from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.config import settings
from app.datahub import live_scan
from app.models import SaveIdentity


@pytest.fixture(autouse=True)
def _clean_state():
    live_scan.reset_for_tests()
    yield
    live_scan.reset_for_tests()


def test_reader_path_prefers_configured_path(tmp_path, monkeypatch):
    reader = tmp_path / "ScoutMind.LiveReader.exe"
    reader.write_bytes(b"stub")
    monkeypatch.setattr(settings, "reader_path", str(reader))
    assert live_scan.reader_executable() == reader


def test_live_scan_endpoint_without_reader_returns_503(client, save, monkeypatch):
    monkeypatch.setattr(live_scan, "reader_executable", lambda: None)
    response = client.post("/api/v1/data-hub/live-scan")
    assert response.status_code == 503, response.text
    assert response.json()["error"]["code"] == "reader_not_found"

    status = client.get("/api/v1/data-hub/live-scan")
    assert status.status_code == 200
    assert status.json()["state"] == "idle"


def test_live_scan_runs_reader_then_imports(client, save, monkeypatch, tmp_path):
    root = tmp_path / "fmreader"
    folder = root / "20260101-000000-000"
    folder.mkdir(parents=True)
    (folder / "dump.json").write_bytes(b'{"meta": {}, "players": []}')

    class _Completed:
        returncode = 0
        stdout = b'{"scanId": "scan-1", "playersCount": 1}'
        stderr = b""

    calls: dict[str, object] = {}

    def _fake_run(command, **kwargs):
        calls["command"] = command
        return _Completed()

    class _FakeEngine:
        def __init__(self, session) -> None:
            calls["session"] = session

        def run(self, save_id, raw, *, filename=None, **kwargs):
            calls["save_id"] = save_id
            calls["raw"] = raw
            calls["filename"] = filename
            return SimpleNamespace(
                status="PASS",
                payload=lambda: {"counts": {"created": 1, "players": 1, "snapshots": 1, "transfers": 0}},
            )

    monkeypatch.setattr(live_scan, "reader_executable", lambda: Path("ScoutMind.LiveReader.exe"))
    monkeypatch.setattr(live_scan, "_DUMP_ROOT", root)
    monkeypatch.setattr(live_scan.subprocess, "run", _fake_run)
    monkeypatch.setattr(live_scan, "AutomaticDataImportEngine", _FakeEngine)

    outcome = live_scan.start(save.id)
    assert outcome["started"] is True
    for _ in range(50):
        if live_scan.status()["state"] in {"done", "failed"}:
            break
        time.sleep(0.05)

    job = live_scan.status()
    assert job["state"] == "done", job
    assert job["counts"]["players"] == 1
    assert calls["save_id"] == save.id
    assert calls["raw"].startswith(b'{"meta"')
    assert calls["filename"] == "dump.json"
    assert calls["command"][1] == "scan"


def test_live_scan_maps_probe_failure_to_actionable_message(monkeypatch):
    class _Completed:
        returncode = 4
        stdout = '{"failureReason": "探测 integrity 失败：至少定位到 20 名去重球员（候选 8）"}'.encode("utf-8")
        stderr = b""

    monkeypatch.setattr(live_scan, "reader_executable", lambda: Path("ScoutMind.LiveReader.exe"))
    monkeypatch.setattr(live_scan.subprocess, "run", lambda *args, **kwargs: _Completed())

    live_scan._run(1)
    job = live_scan.status()
    assert job["state"] == "failed"
    assert "尚未完全载入" in job["message"]


def test_save_files_are_listed_and_validated(tmp_path, monkeypatch):
    games = tmp_path / "games"
    games.mkdir()
    current = games / "我的存档.fm"
    current.write_bytes(b"x")
    other = tmp_path / "outside.fm"
    other.write_bytes(b"x")
    monkeypatch.setattr(live_scan, "save_directories", lambda: [games])

    items = live_scan.list_save_files()
    assert [item["name"] for item in items] == ["我的存档.fm"]
    assert live_scan.resolve_save_file(str(current)) == current.resolve()
    with pytest.raises(live_scan.LiveScanError):
        live_scan.resolve_save_file(str(other))


def test_choosing_save_file_registers_and_verifies_identity(db, save, monkeypatch):
    payload = {
        "status": "candidate",
        "identity": {
            "fingerprint": "si:v1:file:" + "a" * 64,
            "kind": "save_file",
            "version": 1,
            "confidence": "medium",
        },
        "session": {"game_build": "26620374", "plugin_version": "27.1", "session_key": "125068:1:26620374"},
        "evidence": [
            {
                "type": "SAVE_FILE_METADATA",
                "source": "file",
                "hash": "b" * 64,
                "version": "171096560",
                "confidence": "medium",
                "detail": "存档文件稳定元数据",
            }
        ],
        "ambiguous": False,
    }
    monkeypatch.setattr(live_scan, "_reader_identity", lambda reader, save_file: payload)

    identity_id = live_scan._ensure_identity(db, save, Path("ScoutMind.LiveReader.exe"), "我的存档.fm")
    assert identity_id is not None
    identity = db.get(SaveIdentity, identity_id)
    assert identity.identity_status == "verified"
    assert identity.identity_kind == "save_file"

    # 已确认后重复同步不再调用读取器身份步骤
    monkeypatch.setattr(
        live_scan, "_reader_identity", lambda reader, save_file: pytest.fail("不应重复确认身份")
    )
    assert live_scan._ensure_identity(db, save, Path("ScoutMind.LiveReader.exe"), None) == identity_id
