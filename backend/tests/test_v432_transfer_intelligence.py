"""V4.3.2 Phase 2：引援需求、七维适配评分与续约方案。"""

from __future__ import annotations

from sqlalchemy import select

from app.models import FmSave, Player, PlayerInstance
from app.services import recruitment_needs, transfer_fit
from tests.helpers import club_row, import_document, player_row, scan_document

DIMENSION_KEYS = [
    "ability_fit",
    "tactical_fit",
    "squad_need",
    "financial_fit",
    "development_value",
    "availability",
    "data_confidence",
]


def _seed(db, save: FmSave, *, user_club: bool = True) -> None:
    import_document(
        db,
        scan_document(
            scan_id=f"v432-transfer-{save.id}-{user_club}",
            clubs=[club_row("C1", "Northbridge United", user_club=user_club)],
            players=[
                player_row("P1", "Zhang Wei", ca=150, pa=170, position="ST", age=22),
                player_row("P2", "Li Ming", ca=140, pa=150, position="ST", age=30),
            ],
        ),
    )
    db.commit()


def _instance(db, save: FmSave, name: str) -> PlayerInstance:
    return db.scalar(
        select(PlayerInstance)
        .join(Player, Player.id == PlayerInstance.player_id)
        .where(PlayerInstance.fm_save_id == save.id, Player.full_name == name)
    )


def test_recruitment_needs_generated_from_squad(client, db, save: FmSave) -> None:
    _seed(db, save)

    data = recruitment_needs.build(db, save.id)

    assert data["available"] is True
    assert data["club"]["name"] == "Northbridge United"
    assert data["items"], "阵容短板应生成至少一条需求"
    for item in data["items"]:
        assert item["position_slot"]
        assert item["priority"] in {"critical", "high", "medium", "low"}
        assert item["reason"]
        assert item["source"]
        assert item["budget"]["state"] == "unknown"
    assert data["summary"]["total"] == len(data["items"])


def test_recruitment_needs_unavailable_without_club(client, db, save: FmSave) -> None:
    data = recruitment_needs.build(db, save.id)

    assert data["available"] is False
    assert data["items"] == []
    assert "俱乐部" in data["reason"]


def test_transfer_fit_has_seven_dimensions(client, db, save: FmSave) -> None:
    _seed(db, save)
    instance = _instance(db, save, "Zhang Wei")

    result = transfer_fit.score(db, save.id, instance.id)

    assert [item["key"] for item in result["dimensions"]] == DIMENSION_KEYS
    assert result["score"] is not None
    assert result["grade"] in {"S", "A", "B", "C", "D"}
    squad_need = next(item for item in result["dimensions"] if item["key"] == "squad_need")
    assert squad_need["value"] is not None
    financial = next(item for item in result["dimensions"] if item["key"] == "financial_fit")
    assert financial["value"] is None
    assert "transfer_budget" in financial["missing"]
    data_conf = next(item for item in result["dimensions"] if item["key"] == "data_confidence")
    assert data_conf["value"] is not None and data_conf["value"] > 0


def test_transfer_fit_uses_budget_when_provided(client, db, save: FmSave) -> None:
    _seed(db, save)
    instance = _instance(db, save, "Zhang Wei")

    result = transfer_fit.score(db, save.id, instance.id, budget=10_000_000, wage_cap=100_000)

    financial = next(item for item in result["dimensions"] if item["key"] == "financial_fit")
    assert financial["value"] is not None
    assert financial["missing"] == []


def test_renewal_plan_keeps_unknown_cost_explicit(client, db, save: FmSave) -> None:
    _seed(db, save)
    instance = _instance(db, save, "Zhang Wei")

    plan = transfer_fit.renewal_plan(db, save.id, instance.id)

    assert plan["recommendation"] in {"extend", "compare_offers", "sell_now", "expired", "insufficient_data"}
    assert plan["renew"]["estimated_new_wage"] is None
    assert plan["cost_difference"]["state"] == "unknown"
    assert plan["player"]["name"] == "Zhang Wei"


def test_transfer_intelligence_endpoints(client, db, save: FmSave) -> None:
    _seed(db, save)
    instance = _instance(db, save, "Zhang Wei")

    assert client.get("/api/v1/recruitment/needs").status_code == 200
    fit = client.get(f"/api/v1/transfer/fit/{instance.id}?budget=10000000")
    assert fit.status_code == 200
    assert [item["key"] for item in fit.json()["dimensions"]] == DIMENSION_KEYS
    renewal = client.get(f"/api/v1/transfer/renewal/{instance.id}")
    assert renewal.status_code == 200
    assert renewal.json()["cost_difference"]["state"] == "unknown"
