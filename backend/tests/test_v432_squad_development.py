"""V4.3.2 Phase 4：阵容角色、发展计划、合同风险与阵容风险中心。"""

from __future__ import annotations

from app.models import FmSave
from app.services import squad_development
from tests.helpers import club_row, import_document, player_row, scan_document

ROLES = {"core", "important_rotation", "rotation", "prospect", "fringe", "sellable"}


def _seed(db, save: FmSave, *, user_club: bool = True) -> None:
    import_document(
        db,
        scan_document(
            scan_id=f"v432-dev-{save.id}-{user_club}",
            clubs=[club_row("C1", "Northbridge United", user_club=user_club)],
            players=[
                player_row("P1", "Zhang Wei", ca=150, pa=170, position="ST", age=26),
                player_row("P2", "Li Ming", ca=145, pa=150, position="ST", age=32, contract_end="2026-12-31"),
                player_row("P3", "Wang Lei", ca=120, pa=160, position="ST", age=18),
                player_row("P4", "Chen Hao", ca=140, pa=145, position="DC", age=27),
                player_row("P5", "Liu Yang", ca=135, pa=140, position="DC", age=24),
            ],
        ),
    )
    db.commit()


def test_roles_cover_every_player(client, db, save: FmSave) -> None:
    _seed(db, save)

    data = squad_development.roles(db, save.id)

    assert data["available"] is True
    assert len(data["items"]) == 5
    assert sum(data["summary"].values()) == 5
    for item in data["items"]:
        assert item["role"] in ROLES
        assert item["evidence"]
        assert item["role_label"]
    assert data["summary"].get("core", 0) >= 1
    assert data["summary"].get("prospect", 0) >= 1


def test_development_plan_marks_trend_unavailable(client, db, save: FmSave) -> None:
    _seed(db, save)

    data = squad_development.development_plan(db, save.id)

    assert data["available"] is True
    assert data["items"], "年轻球员应进入发展计划"
    assert all(item["trend_available"] is False for item in data["items"])
    assert any("两个独立观测点" in gap for gap in data["gaps"])
    prospect = next(item for item in data["items"] if item["role"] == "prospect")
    assert prospect["priority"] in {"high", "medium", "low"}
    assert prospect["trend_available"] is False


def test_contract_risk_center_flags_expiring_key_player(client, db, save: FmSave) -> None:
    _seed(db, save)

    data = squad_development.contract_risk_center(db, save.id)

    assert data["available"] is True
    assert data["items"]
    critical = [item for item in data["items"] if item["priority"] == "critical"]
    assert any(item["name"] == "Li Ming" for item in critical)
    assert any("到期" in reason for item in data["items"] for reason in item["reasons"])


def test_risk_center_includes_unknowns_not_healthy(client, db, save: FmSave) -> None:
    _seed(db, save)

    data = squad_development.risk_center(db, save.id)

    assert data["available"] is True
    categories = {item["category"] for item in data["categories"]}
    assert "position_depth" in categories
    assert "contract" in categories
    availability = next(item for item in data["categories"] if item["category"] == "availability")
    financial = next(item for item in data["categories"] if item["category"] == "financial")
    assert availability["severity"] == "unknown"
    assert financial["severity"] == "unknown"
    assert data["summary"]["total"] == len(data["categories"])


def test_role_and_risk_endpoints(client, db, save: FmSave) -> None:
    _seed(db, save)

    roles = client.get("/api/v1/squad/roles")
    assert roles.status_code == 200
    assert len(roles.json()["items"]) == 5

    plan = client.get("/api/v1/development/plan")
    assert plan.status_code == 200
    assert plan.json()["available"] is True

    risk = client.get("/api/v1/squad/risk-center")
    assert risk.status_code == 200
    assert risk.json()["summary"]["total"] > 0
