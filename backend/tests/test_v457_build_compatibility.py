"""V4.5.7 构建兼容性：识别、细分状态、自动验证入口。"""

from __future__ import annotations

import json
from datetime import datetime

import pytest

from app.api import routes_datahub
from app.datahub.game_detection import GameDetection
from app.models import ReaderCompatibility
from app.services import build_compatibility as bc


@pytest.fixture(autouse=True)
def _reset_jobs():
    bc.reset_for_tests()
    yield
    bc.reset_for_tests()


@pytest.mark.parametrize(
    ("raw", "expected", "error"),
    [
        ("26797085", "26797085", None),
        (" 26797085 ", "26797085", None),
        ("build-26797085", "26797085", None),
        ("0026797085", "26797085", None),
        ("", None, "empty"),
        (None, None, "empty"),
        ("6000.3.18.9883062", None, "format"),
        ("27.1.0+2505117", None, "format"),
        ("abc", None, "format"),
    ],
)
def test_normalize_build(raw, expected, error):
    value, code = bc.normalize_build(raw)
    assert value == expected
    assert code == error


def test_unregistered_build_is_detected_not_silently_supported(db):
    detail = bc.describe(db, "26797085")
    assert detail["state"] == bc.DETECTED
    assert detail["can_sync"] is False
    assert detail["needs_validation"] is True
    assert "26797085" in detail["message"]
    assert "尚未登记" not in detail["message"]


def test_verified_registry_row_is_compatible(db):
    db.add(
        ReaderCompatibility(
            app_id="4530370",
            build_id="26797085",
            plugin_version="27.1.0+2505117",
            status="verified",
            notes="test",
            verified_at=datetime(2026, 12, 1),
        )
    )
    db.commit()
    detail = bc.describe(db, "26797085")
    assert detail["state"] == bc.COMPATIBLE
    assert detail["can_sync"] is True


def test_candidate_row_still_requires_validation(db):
    db.add(
        ReaderCompatibility(
            app_id="4530370",
            build_id="26797085",
            plugin_version="27.1.0+2505117",
            status="candidate",
            notes="test",
        )
    )
    db.commit()
    detail = bc.describe(db, "26797085")
    assert detail["state"] == bc.PENDING_VALIDATION
    assert detail["can_sync"] is False


@pytest.mark.parametrize(
    ("verdict", "state"),
    [
        ("incompatible", bc.INCOMPATIBLE),
        ("partially_compatible", bc.PARTIALLY_COMPATIBLE),
        ("validation_failed", bc.VALIDATION_FAILED),
        ("blocked", bc.BLOCKED),
    ],
)
def test_validation_report_drives_state(db, tmp_path, monkeypatch, verdict, state):
    monkeypatch.setattr(bc, "report_path", lambda build: tmp_path / f"{build}.json")
    (tmp_path / "26797085.json").write_text(
        json.dumps({"verdict": verdict, "summary": "报告结论", "failed_checks": ["players: 0"]}),
        encoding="utf-8",
    )
    detail = bc.describe(db, "26797085")
    assert detail["state"] == state
    assert detail["can_sync"] is False


def test_camel_case_report_is_normalized(db, tmp_path, monkeypatch):
    """读取器用 camelCase 输出；后端必须归一化，否则会“验证通过但不登记”。"""
    monkeypatch.setattr(bc, "report_path", lambda build: tmp_path / f"{build}.json")
    (tmp_path / "26797085.json").write_text(
        json.dumps(
            {
                "verdict": "compatible",
                "overlayWritten": True,
                "pluginVersion": "27.1.1+2511875",
                "readerVersion": "0.1.0",
                "validationRulesVersion": "1",
                "generatedAt": "2026-12-04T13:39:52Z",
            }
        ),
        encoding="utf-8",
    )
    detail = bc.describe(db, "26797085")
    # 报告只说明读取器通过；登记表没记录前仍然不能直接放行。
    assert detail["state"] == bc.PENDING_VALIDATION
    assert detail["plugin_version"] == "27.1.1+2511875"
    assert detail["last_checked_at"] == "2026-12-04T13:39:52Z"


def test_engine_version_is_rejected_as_build_number(db):
    detail = bc.describe(db, "6000.3.18.9883062")
    assert detail["state"] == bc.UNKNOWN
    assert detail["parse_error"] == "format"
    assert detail["build"] is None


def test_missing_build_is_unknown_not_unsupported(db):
    detail = bc.describe(db, None)
    assert detail["state"] == bc.UNKNOWN
    assert detail["parse_error"] == "empty"


def test_status_endpoint_explains_new_build(client, save, monkeypatch):
    monkeypatch.setattr(
        routes_datahub,
        "detect_game",
        lambda: GameDetection(running=True, detected=True, pid=1, build_id="26797085"),
    )
    body = client.get("/api/v1/data-hub/status").json()
    assert body["game"]["compatibility"] == "unsupported"  # 旧字段保持阻断语义
    assert body["game"]["compatibility_state"] == "DETECTED"
    assert body["game"]["compatibility_detail"]["build"] == "26797085"
    assert body["save"]["can_sync"] is False
    assert "26797085" in body["save"]["message"]


def test_build_compatibility_endpoint(client, save, monkeypatch):
    monkeypatch.setattr(
        routes_datahub,
        "detect_game",
        lambda: GameDetection(running=True, detected=True, pid=1, build_id="26797085"),
    )
    body = client.get("/api/v1/data-hub/compatibility/build").json()
    assert body["state"] == "DETECTED"
    assert body["detected_build"] == "26797085"


def test_validate_endpoint_requires_real_build(client, save, monkeypatch):
    monkeypatch.setattr(
        routes_datahub,
        "detect_game",
        lambda: GameDetection(running=True, detected=True, pid=1),
    )
    response = client.post("/api/v1/data-hub/compatibility/validate")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "build_not_verifiable"


def test_start_validation_dedupes_running_job():
    first = bc.start_validation("26797085")
    second = bc.start_validation("26797085")
    assert first["build"] == "26797085"
    assert second["state"] in {"queued", "running", "failed", "done"}
