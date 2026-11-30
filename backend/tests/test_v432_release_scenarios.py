"""V4.3.2 Phase 8：十个真实业务场景的自动化验收。

这些场景组合了上下文、任务隔离、转会、市场、阵容、可信度与修复链路；
断言只使用真实可读数据，未知值必须保持 unknown。
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, select

from app.agent_runtime import AgentRuntime
from app.agent_runtime.model_provider import RuleProvider
from app.agent_runtime.state import Limits
from app.clubs import ClubResolver
from app.models import AgentTask, AiReport, Club, FmSave, Player, PlayerInstance, PlayerSnapshot, Transfer, User
from app.services import club_context, director_brief, recruitment_needs, squad_development, transfer_fit, data_trust
from app.services.manager_career import sync_career
from app.services.market_knowledge import MIN_SAMPLE, market_baseline
from app.services.squad_diagnostics import diagnosis_status
from tests.conftest import SessionFactory
from tests.helpers import club_row, import_document, player_row, scan_document


def _seed(db, save: FmSave, *, extra: bool = False) -> None:
    players = [
        player_row("P1", "Zhang Wei", ca=150, pa=170, position="ST", age=26),
        player_row("P2", "Li Ming", ca=145, pa=150, position="ST", age=32, contract_end="2026-12-31"),
    ]
    if extra:
        players.append(player_row("P9", "New Player", ca=130, pa=150, position="DC", age=21))
    import_document(
        db,
        scan_document(
            scan_id=f"v432-scenario-{save.id}-{extra}",
            clubs=[club_row("C1", "Northbridge United", user_club=True), club_row("C2", "Kingsport City")],
            players=players,
        ),
    )
    db.commit()


def _instance(db, save: FmSave, name: str) -> PlayerInstance:
    return db.scalar(
        select(PlayerInstance)
        .join(Player, Player.id == PlayerInstance.player_id)
        .where(PlayerInstance.fm_save_id == save.id, Player.full_name == name)
    )


def _limits() -> Limits:
    return Limits(
        max_steps=6,
        max_tool_calls=4,
        task_timeout_seconds=60,
        model_timeout_seconds=5,
        tool_timeout_seconds=5,
        max_concurrent_tasks=1,
        event_buffer=50,
        approval_ttl_seconds=60,
        max_tool_retries=2,
        max_evidence_attempts=1,
    )


def _runtime() -> AgentRuntime:
    from langgraph.checkpoint.memory import InMemorySaver

    return AgentRuntime(session_factory=SessionFactory, provider=RuleProvider(), checkpointer=InMemorySaver(), limits=_limits())


def test_scenario_a_empty_save_is_unknown_not_fake(client, db, save: FmSave) -> None:
    context = club_context.build(db, save.id)
    brief = director_brief.build(db, save.id)
    needs = recruitment_needs.build(db, save.id)

    assert context["club"] is None
    assert brief["confidence"] == "none"
    assert needs["available"] is False
    assert all(item["detail"] not in {"0", ""} for section in brief["sections"] for item in section["items"])


def test_scenario_b_imported_save_has_real_context(client, db, save: FmSave) -> None:
    _seed(db, save)

    context = club_context.build(db, save.id)
    brief = director_brief.build(db, save.id)

    assert context["club"]["name"] == "Northbridge United"
    assert context["season"] == "2026/27"
    assert brief["sections"][0]["items"]


def test_scenario_c_club_switch_stales_old_task(client, db, save: FmSave) -> None:
    _seed(db, save)
    runtime = _runtime()
    user = db.scalar(select(User))
    task = runtime.create_task(db, user=user, save=save, goal="分析阵容", task_type="squad")
    club = db.query(Club).filter(Club.fm_save_id == save.id, Club.name == "Kingsport City").one()
    ClubResolver(db, save.id).set_user_club(club.id, source="manual")
    db.commit()
    sync_career(db, save.id, trigger="club_switch", source="manual")
    db.commit()

    result = runtime.run(task.id)

    assert result["execution_status"] == "stale_context"
    assert int(db.scalar(select(func.count()).select_from(AiReport)) or 0) == 0


def test_scenario_d_transfer_fit_budget_unknown_then_known(client, db, save: FmSave) -> None:
    _seed(db, save)
    instance = _instance(db, save, "Zhang Wei")

    unknown = transfer_fit.score(db, save.id, instance.id)
    known = transfer_fit.score(db, save.id, instance.id, budget=10_000_000, wage_cap=100_000)

    assert next(item for item in unknown["dimensions"] if item["key"] == "financial_fit")["value"] is None
    assert next(item for item in known["dimensions"] if item["key"] == "financial_fit")["value"] is not None


def test_scenario_e_contract_risk_and_renewal(client, db, save: FmSave) -> None:
    _seed(db, save)
    risks = squad_development.contract_risk_center(db, save.id)
    plan = transfer_fit.renewal_plan(db, save.id, _instance(db, save, "Li Ming").id)

    assert any(item["name"] == "Li Ming" and item["priority"] == "critical" for item in risks["items"])
    assert plan["cost_difference"]["state"] == "unknown"
    assert plan["renew"]["estimated_new_wage"] is None


def test_scenario_f_market_history_is_labelled(client, db, save: FmSave) -> None:
    _seed(db, save)
    instance = _instance(db, save, "Zhang Wei")
    for index in range(MIN_SAMPLE):
        db.add(
            Transfer(
                fm_save_id=save.id,
                source_record_id=f"scenario-{index}",
                player_instance_id=instance.id,
                player_name="Zhang Wei",
                transfer_date=date(2025, 8, 1),
                season="2025/26",
                transfer_type="permanent",
                status="completed",
                currency="EUR",
                effective_fee=float(2_000_000 + index * 100_000),
                player_age_at_transfer=25,
                player_ca_at_transfer=150,
                source="test",
            )
        )
    db.commit()

    baseline = market_baseline(db, save.id, {"season": "2026/27", "position_group": "FW"})

    assert baseline["historical_reference"] is True
    assert baseline["not_a_quote"] is True
    assert baseline["median"] is not None


def test_scenario_g_conflict_is_not_auto_repaired(client, db, save: FmSave) -> None:
    _seed(db, save)
    snapshot = db.scalar(
        select(PlayerSnapshot)
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(PlayerInstance.fm_save_id == save.id)
        .limit(1)
    )
    snapshot.ca = 199
    snapshot.pa = 150
    db.commit()

    view = data_trust.trust_v2(db, save.id)
    preview = data_trust.repair_preview(db, save.id)

    assert "integrity" in view["conflicts"]
    assert all(item["field"] not in {"ca", "pa"} for item in preview["fixable"])


def test_scenario_h_repair_is_audited_and_revertible(client, db, save: FmSave) -> None:
    _seed(db, save)
    player = db.scalar(
        select(Player).join(PlayerInstance, PlayerInstance.player_id == Player.id).where(PlayerInstance.fm_save_id == save.id)
    )
    player.full_name = "  Zhang Wei  "
    db.commit()

    preview = data_trust.repair_preview(db, save.id)
    candidate = next(item for item in preview["fixable"] if item["field"] == "full_name")
    result = data_trust.apply_repairs(db, save.id, [candidate["candidate_id"]])
    record_id = result["applied"][0]["record_id"]
    assert data_trust.repair_history(db, save.id)["items"][0]["id"] == record_id
    data_trust.revert_repair(db, save.id, record_id)
    db.expire_all()
    assert player.full_name == "  Zhang Wei  "


def test_scenario_i_diagnosis_becomes_stale_after_new_data(client, db, save: FmSave) -> None:
    _seed(db, save)
    before = diagnosis_status(db, save.id)
    assert before["has_baseline"] is True and before["stale"] is False

    snapshot = db.scalar(
        select(PlayerSnapshot)
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(PlayerInstance.fm_save_id == save.id)
        .limit(1)
    )
    snapshot.ca = 120
    db.commit()
    db.expire_all()

    after = diagnosis_status(db, save.id)
    assert after["stale"] is True


def test_scenario_j_normal_task_completes_and_writes_report(client, db, save: FmSave) -> None:
    _seed(db, save)
    runtime = _runtime()
    user = db.scalar(select(User))
    task = runtime.create_task(db, user=user, save=save, goal="我的阵容怎么样？", task_type="squad")

    result = runtime.run(task.id)

    assert result["execution_status"] == "completed"
    db.expire_all()
    assert db.get(AgentTask, task.id).status == "completed"
    assert int(db.scalar(select(func.count()).select_from(AiReport)) or 0) >= 1
