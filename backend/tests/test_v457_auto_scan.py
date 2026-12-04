"""V4.5.7：游戏重启 / 存档载入后自动扫描的监督器测试。

监督器不依赖真实游戏：进程、存档候选、扫描状态都通过注入或 monkeypatch 提供，
测试只验证触发条件、去重、退避与存档隔离保护。
"""

from __future__ import annotations

import json

import pytest

from app.datahub import auto_scan
from app.datahub.game_detection import GameDetection


def _candidate(mtime: str = "2026-12-04T12:59:46+00:00", size: int = 100) -> dict:
    return {
        "name": "hu kun-埃弗顿.fm",
        "path": r"C:\Users\test\Documents\Sports Interactive\Football Manager 27\games\hu kun-埃弗顿.fm",
        "size": size,
        "modified_at": mtime,
    }


class _Scan:
    """可编排的 live_scan 替身。"""

    def __init__(self) -> None:
        self.state = "idle"
        self.message = None
        self.counts = None
        self.started: list[tuple[int, str]] = []

    def status(self) -> dict:
        return {
            "state": self.state,
            "stage": self.state,
            "message": self.message,
            "counts": self.counts,
        }

    def start(self, save_id: int, save_file=None, *, trigger: str = "manual") -> dict:
        self.started.append((save_id, trigger))
        self.state = "scanning"
        return {"started": True}

    def finish(self, players: int = 10) -> None:
        self.state = "done"
        self.counts = {"players": players, "clubs": 2}

    def fail(self, message: str) -> None:
        self.state = "failed"
        self.message = message


@pytest.fixture()
def runtime(tmp_path, monkeypatch):
    monkeypatch.setattr(auto_scan, "enabled", lambda: True)
    scan = _Scan()
    monkeypatch.setattr(auto_scan.live_scan, "status", scan.status)
    monkeypatch.setattr(auto_scan.live_scan, "start", scan.start)
    game = {"value": GameDetection(running=False, detected=True)}
    candidates = {"value": [_candidate()]}
    resolved = {"value": (1, "")}
    runner = auto_scan.AutoScanRuntime(
        state_path=tmp_path / "auto-scan-state.json",
        game_provider=lambda: game["value"],
        candidate_provider=lambda: candidates["value"],
        save_resolver=lambda candidate: resolved["value"],
    )
    return runner, scan, game, candidates, resolved, monkeypatch


def test_disabled_in_source_environment(monkeypatch):
    """源码/测试进程默认不启用自动扫描，避免测试与开发环境偷偷读游戏内存。"""
    monkeypatch.delenv(auto_scan.ENV_FLAG, raising=False)
    if getattr(auto_scan.sys, "frozen", False):
        pytest.skip("打包环境默认开启")
    assert auto_scan.enabled() is False
    monkeypatch.setenv(auto_scan.ENV_FLAG, "1")
    assert auto_scan.enabled() is True
    monkeypatch.setenv(auto_scan.ENV_FLAG, "0")
    assert auto_scan.enabled() is False


def test_waits_when_game_not_running(runtime):
    runner, scan, game, candidates, resolved, _ = runtime
    result = runner.tick(now=1000.0)
    assert result["phase"] == "waiting_game"
    assert scan.started == []


def test_starts_scan_when_game_running(runtime):
    runner, scan, game, candidates, resolved, _ = runtime
    game["value"] = GameDetection(running=True, detected=True, pid=777)
    result = runner.tick(now=1000.0)
    assert result["phase"] == "scanning"
    assert scan.started == [(1, "auto")]


def test_same_fingerprint_is_not_scanned_twice(runtime):
    runner, scan, game, candidates, resolved, _ = runtime
    game["value"] = GameDetection(running=True, detected=True, pid=777)
    runner.tick(now=1000.0)
    scan.finish(players=42)
    result = runner.tick(now=1030.0)
    assert result["phase"] == "done"
    assert result["last_success"]["players"] == 42
    runner.tick(now=1060.0)
    assert scan.started == [(1, "auto")]


def test_saved_file_change_triggers_again(runtime):
    runner, scan, game, candidates, resolved, _ = runtime
    game["value"] = GameDetection(running=True, detected=True, pid=777)
    runner.tick(now=1000.0)
    scan.finish()
    runner.tick(now=1030.0)
    candidates["value"] = [_candidate(mtime="2026-12-04T13:30:00+00:00", size=120)]
    scan.state = "idle"
    result = runner.tick(now=1060.0)
    assert result["phase"] == "scanning"
    assert len(scan.started) == 2


def test_not_ready_failure_retries_with_backoff(runtime):
    runner, scan, game, candidates, resolved, _ = runtime
    game["value"] = GameDetection(running=True, detected=True, pid=777)
    runner.tick(now=1000.0)
    scan.fail("游戏存档尚未完全载入：请进入存档并等待世界加载完成后再扫描")
    result = runner.tick(now=1030.0)
    assert result["last_attempt"]["retryable"] is True
    result = runner.tick(now=1040.0)
    assert result["phase"] == "retrying"
    assert scan.started == [(1, "auto")]
    result = runner.tick(now=1100.0)
    assert result["phase"] == "scanning"
    assert len(scan.started) == 2


def test_permanent_failure_is_not_retried(runtime):
    runner, scan, game, candidates, resolved, _ = runtime
    game["value"] = GameDetection(running=True, detected=True, pid=777)
    runner.tick(now=1000.0)
    scan.fail("当前 FM27 构建不在已验证列表中，读取器拒绝扫描")
    runner.tick(now=1030.0)
    result = runner.tick(now=2000.0)
    assert result["phase"] == "failed"
    assert len(scan.started) == 1


def test_unconfirmed_save_is_not_scanned(runtime):
    runner, scan, game, candidates, resolved, _ = runtime
    game["value"] = GameDetection(running=True, detected=True, pid=777)
    resolved["value"] = (None, "检测到的存档与已确认身份不一致")
    result = runner.tick(now=1000.0)
    assert result["phase"] == "awaiting_confirmation"
    assert scan.started == []


def test_state_is_persisted_and_reused(tmp_path, runtime):
    runner, scan, game, candidates, resolved, monkeypatch = runtime
    game["value"] = GameDetection(running=True, detected=True, pid=777)
    runner.tick(now=1000.0)
    scan.finish(players=7)
    runner.tick(now=1030.0)
    payload = json.loads((tmp_path / "auto-scan-state.json").read_text(encoding="utf-8"))
    assert payload["last_success"]["players"] == 7

    fresh = auto_scan.AutoScanRuntime(
        state_path=tmp_path / "auto-scan-state.json",
        game_provider=lambda: game["value"],
        candidate_provider=lambda: candidates["value"],
        save_resolver=lambda candidate: resolved["value"],
    )
    result = fresh.tick(now=2000.0)
    assert result["phase"] == "done"
    assert len(scan.started) == 1


def test_club_equivalence_tolerates_suffixes():
    from app.datahub.live_scan import _clubs_equivalent

    assert _clubs_equivalent("埃弗顿", "埃弗顿足球俱乐部") is True
    assert _clubs_equivalent("埃弗顿足球俱乐部", "北京国安") is False


def test_endpoint_reports_disabled(client, monkeypatch):
    monkeypatch.delenv(auto_scan.ENV_FLAG, raising=False)
    try:
        response = client.get("/api/v1/data-hub/auto-scan")
        assert response.status_code == 200
        body = response.json()
        assert body["enabled"] is False
        assert body["phase"] in {"disabled", "idle"}
    finally:
        auto_scan.reset_for_tests()
