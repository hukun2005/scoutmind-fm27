"""V4.3 Phase 2：专业 Agent 与 Decision Reviewer 的职责边界与证据约束。"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select

from app.agent_runtime import AgentRuntime
from app.agent_runtime.model_provider import RuleProvider
from app.agent_runtime.specialists import (
    SpecialistContext,
    SquadAnalyst,
    run_specialists,
)
from app.agent_runtime.state import Limits
from app.models import AgentTask, FmSave, User
from tests.conftest import SessionFactory
from tests.helpers import club_row, import_document, player_row, scan_document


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

    return AgentRuntime(
        session_factory=SessionFactory,
        provider=RuleProvider(),
        checkpointer=InMemorySaver(),
        limits=_limits(),
    )


def _seed(db, save: FmSave) -> None:
    document = scan_document(
        scan_id=f"v43-sp-{save.id}",
        clubs=[club_row("C1", "Northbridge United", user_club=True), club_row("C2", "Kingsport City")],
        players=[
            player_row("P1", "Zhang Wei", ca=150, pa=170, position="ST", age=21),
            player_row("P2", "Li Ming", ca=120, pa=150, position="CB", age=19),
        ],
    )
    import_document(db, document)
    db.commit()


def _create(runtime: AgentRuntime, db, save: FmSave, goal: str) -> AgentTask:
    user = db.scalar(select(User))
    return runtime.create_task(db, user=user, save=save, goal=goal, task_type="general")


def test_squad_task_runs_collaborating_specialists(client, db, save: FmSave) -> None:
    _seed(db, save)
    runtime = _runtime()
    task = _create(runtime, db, save, "我的阵容结构怎么样？")
    result = runtime.run(task.id)

    assert result["execution_status"] == "completed", result.get("error")
    reports = {report["agent"]: report for report in result["specialist_reports"]}
    assert {"squad", "tactical", "financial", "development"} <= set(reports)
    squad = reports["squad"]
    assert squad["status"] == "ok"
    size = next(item for item in squad["findings"] if item["key"] == "squad_size")
    assert size["value"] == 2
    assert size["evidence"] in {item["key"] for item in result["evidence"]}

    review = result["decision_review"]
    assert review["status"] in {"pass", "warn"}
    assert "specialists" in result["final_report"]
    assert result["final_report"]["decision_review"]["status"] == review["status"]


def test_recruitment_task_selects_cross_domain_agents(client, db, save: FmSave) -> None:
    _seed(db, save)
    runtime = _runtime()
    task = _create(runtime, db, save, "帮我找一个年轻前锋，预算 3000 万")
    result = runtime.run(task.id)

    assert result["execution_status"] == "completed", result.get("error")
    assert {"squad", "transfer", "scout", "financial"} <= set(result["selected_agents"])
    agents = {report["agent"] for report in result["specialist_reports"]}
    assert {"transfer", "scout"} <= agents


def test_reviewer_flags_budget_conflict() -> None:
    ctx = SpecialistContext(
        save_id=1,
        task_type="valuation",
        club_identity={"status": "resolved", "club_id": 1},
        game_date="2026-11-01",
        tool_results=[
            {
                "plan_tool": "purchase_offers",
                "tool": "generate_purchase_offers",
                "status": "ok",
                "result": {
                    "budget": {"provided": True, "value": 10_000_000},
                    "offers": [{"offer_type": "competitive", "total_committed": 20_000_000}],
                },
                "warnings": [],
            }
        ],
        evidence=[{"key": "tool:0:purchase_offers"}],
        warnings=[],
    )
    _, review = run_specialists(["transfer", "financial"], ctx)

    assert any(item["code"] == "budget_exceeded" for item in review["conflicts"])
    assert review["status"] in {"warn", "blocked"}
    assert review["confidence_cap"] == "medium"


def test_reviewer_blocks_evidence_outside_chain() -> None:
    """没有证据链支撑的 finding 必须阻塞，拒绝给出确定性结论。"""
    ctx = SpecialistContext(
        save_id=1,
        task_type="squad",
        club_identity={"status": "resolved", "club_id": 1},
        game_date="2026-11-01",
        tool_results=[
            {
                "plan_tool": "squad_overview",
                "tool": "get_squad_overview",
                "status": "ok",
                "result": {"squad_size": 25, "score": 78},
                "warnings": [],
            }
        ],
        evidence=[],
        warnings=[],
    )
    _, review = run_specialists(["squad"], ctx)

    assert review["status"] == "blocked"
    assert review["confidence_cap"] == "low"
    assert any(item["code"] == "unverified_evidence" for item in review["conflicts"])


def test_missing_fields_are_not_reported_as_zero() -> None:
    ctx = SpecialistContext(
        save_id=1,
        task_type="squad",
        club_identity={"status": "resolved", "club_id": 1},
        game_date=None,
        tool_results=[
            {
                "plan_tool": "squad_overview",
                "tool": "get_squad_overview",
                "status": "ok",
                "result": {"club": None, "squad_size": None, "score": None, "data_gaps": ["没有阵容数据"]},
                "warnings": ["没有阵容数据"],
            }
        ],
        evidence=[{"key": "tool:0:squad_overview"}],
        warnings=[],
    )
    report = SquadAnalyst().analyze(ctx)

    assert report["status"] == "partial"
    assert not any(item["value"] == 0 for item in report["findings"])
    assert any("没有阵容数据" in gap for gap in report["gaps"])
