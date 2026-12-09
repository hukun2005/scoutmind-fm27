"""V4.3 Phase 1：LangGraph Orchestrator 的统一 State、上下文、证据、交叉验证与可靠性。

覆盖任务书 §四 的硬要求：
* State 必须包含 manager_identity / club_identity / game_date / analysis_plan / selected_agents /
  evidence / warnings / confidence / final_recommendation / approval_required / execution_status。
* 存档/俱乐部上下文来自当前存档；缺失时显式降级，不用电脑时间冒充游戏时间。
* 证据不足触发「补充数据或重新分析」，轮数有上限。
* 工具可恢复失败有限次重试；任务超时安全失败。
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select

from app.agent_runtime import AgentRuntime
from app.agent_runtime.events import TaskEventBus
from app.agent_runtime.exceptions import ToolFailed
from app.agent_runtime.model_provider import MockProvider, RuleProvider
from app.agent_runtime.state import Limits
from app.agent_runtime.tool_adapter import ToolAdapter
from app.models import AgentTask, FmSave, User
from tests.conftest import SessionFactory
from tests.helpers import club_row, import_document, player_row, scan_document

REQUIRED_V43_STATE_FIELDS = {
    "task_id",
    "thread_id",
    "save_id",
    "manager_identity",
    "club_identity",
    "game_date",
    "task_type",
    "analysis_plan",
    "selected_agents",
    "tool_results",
    "evidence",
    "warnings",
    "confidence",
    "confidence_level",
    "final_recommendation",
    "approval_required",
    "execution_status",
}


def _limits(**overrides: Any) -> Limits:
    base = dict(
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
    base.update(overrides)
    return Limits(**base)


def _runtime(provider=None, **limit_overrides: Any) -> AgentRuntime:
    from langgraph.checkpoint.memory import InMemorySaver

    return AgentRuntime(
        session_factory=SessionFactory,
        provider=provider or RuleProvider(),
        checkpointer=InMemorySaver(),
        limits=_limits(**limit_overrides),
    )


def _seed_players(db, save: FmSave, *, user_club: bool = True) -> None:
    document = scan_document(
        scan_id=f"v43-{save.id}",
        clubs=[club_row("C1", "Northbridge United", user_club=user_club), club_row("C2", "Kingsport City")],
        players=[player_row("P1", "Zhang Wei", ca=150, pa=170, position="ST", age=21)],
    )
    if not user_club:
        # 场景是「报文没有声明执教俱乐部」：不能同时保留默认的 myClub 证据。
        document["scan"]["user_club_uid"] = None
    import_document(db, document)
    db.commit()


def _create(runtime: AgentRuntime, db, save: FmSave, goal: str, task_type: str = "general") -> AgentTask:
    user = db.scalar(select(User))
    return runtime.create_task(db, user=user, save=save, goal=goal, task_type=task_type)


def test_state_and_report_expose_v43_fields(client, db, save: FmSave) -> None:
    _seed_players(db, save)
    runtime = _runtime()
    task = _create(runtime, db, save, "我的阵容结构怎么样？")
    result = runtime.run(task.id)

    assert result["execution_status"] == "completed", result.get("error")
    missing = REQUIRED_V43_STATE_FIELDS - set(result)
    assert not missing, f"缺少 V4.3 State 字段：{sorted(missing)}"
    assert "squad" in result["selected_agents"]
    assert result["analysis_plan"][0]["agent"] == "squad"
    assert result["evidence"] and result["evidence"][0]["kind"] == "context"
    assert result["final_recommendation"]["confidence_level"] in {"high", "medium", "low", "none"}

    report = result["final_report"]
    assert report["orchestrator"]["club_identity"]["status"] == "resolved"
    assert report["orchestrator"]["evidence"], "报告必须携带证据链"
    assert report["confidence"] == result["confidence_level"]


def test_context_uses_save_game_date_not_system_clock(client, db, save: FmSave) -> None:
    _seed_players(db, save)
    runtime = _runtime()
    task = _create(runtime, db, save, "我的阵容怎么样？")
    result = runtime.run(task.id)

    assert result["execution_status"] == "completed", result.get("error")
    assert result["club_identity"]["status"] == "resolved"
    assert result["club_identity"]["name"] == "Northbridge United"
    assert result["game_date"] == "2026-11-01"
    assert result["game_date_source"] == "snapshot"


def test_unresolved_club_adds_warning_and_caps_confidence(client, db, save: FmSave) -> None:
    _seed_players(db, save, user_club=False)
    runtime = _runtime()
    task = _create(runtime, db, save, "我的阵容怎么样？")
    result = runtime.run(task.id)

    assert result["execution_status"] == "completed", result.get("error")
    assert result["club_identity"]["status"] == "unresolved"
    assert any("执教俱乐部" in warning for warning in result["warnings"])
    assert result["confidence_level"] in {"low", "none"}
    assert result["confidence"] < 0.75


def test_empty_evidence_triggers_single_supplement_round(client, db, save: FmSave) -> None:
    _seed_players(db, save)
    provider = MockProvider(
        [
            [{"tool": "search_players", "arguments": {"position_group": "GK", "limit": 5}}],
            [{"tool": "squad_overview"}],
        ]
    )
    runtime = _runtime(provider=provider)
    task = _create(runtime, db, save, "找一个能力极高的球员")
    result = runtime.run(task.id)

    assert result["execution_status"] == "completed", result.get("error")
    assert len(provider.calls) == 2, "证据不足时应补充分析一轮"
    assert result["evidence_attempts"] == 1
    assert any("squad_overview" in str(item.get("tool")) for item in result["tool_results"])


def test_tool_failure_is_retried_then_recovers(client, db, save: FmSave, monkeypatch) -> None:
    _seed_players(db, save)
    state = {"failures": 0, "attempts": 0}
    original = ToolAdapter.execute

    def flaky(self, session, save_id, name, arguments, *, cache=None):
        if name == "squad_overview":
            state["attempts"] += 1
            if state["failures"] == 0:
                state["failures"] += 1
                raise ToolFailed("模拟一次可恢复的工具失败")
        return original(self, session, save_id, name, arguments, cache=cache)

    monkeypatch.setattr(ToolAdapter, "execute", flaky)
    runtime = _runtime()
    task = _create(runtime, db, save, "我的阵容怎么样？")
    result = runtime.run(task.id)

    assert result["execution_status"] == "completed", result.get("error")
    assert state["attempts"] == 2, "失败后应重试一次再成功"
    events = TaskEventBus().list_after(db, task.id, 0)
    assert any(event["type"] == "tool_retry" for event in events)


def test_task_timeout_fails_safely(client, db, save: FmSave) -> None:
    _seed_players(db, save)
    runtime = _runtime(task_timeout_seconds=0)
    task = _create(runtime, db, save, "我的阵容怎么样？")
    result = runtime.run(task.id)

    assert result["execution_status"] == "failed"
    assert result["error"]["code"] == "AGENT_TASK_TIMEOUT"


def test_approval_required_flag_tracks_write_tools(client, db, save: FmSave) -> None:
    """写工具（record_negotiation）必须在 State 中标记 approval_required。"""
    from app.models import PlayerInstance, TransferNegotiation

    _seed_players(db, save)
    instance = db.scalar(select(PlayerInstance).where(PlayerInstance.fm_save_id == save.id))
    negotiation = TransferNegotiation(
        fm_save_id=save.id,
        player_instance_id=instance.id,
        direction="buy",
        status="DRAFT",
    )
    db.add(negotiation)
    db.commit()

    provider = MockProvider(
        [
            [
                {
                    "tool": "record_negotiation",
                    "arguments": {"negotiation_id": negotiation.id, "event_type": "note", "note": "电话沟通"},
                }
            ]
        ]
    )
    runtime = _runtime(provider=provider)
    task = _create(runtime, db, save, "记录一次谈判")
    runtime.run(task.id)

    db.expire_all()
    row = db.get(AgentTask, task.id)
    assert row is not None and row.status == "waiting_approval"
    snapshot = runtime.graph.get_state({"configurable": {"thread_id": row.thread_id}})
    assert snapshot.values.get("approval_required") is True
