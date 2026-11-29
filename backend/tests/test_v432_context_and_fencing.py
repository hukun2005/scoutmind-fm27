"""V4.3.2 Phase 1：统一俱乐部上下文、Agent 任务上下文隔离、九段式总监简报。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select

from app.agent_runtime import AgentRuntime
from app.agent_runtime.model_provider import RuleProvider
from app.agent_runtime.state import Limits
from app.clubs import ClubResolver
from app.models import AgentTask, AiReport, Club, FmSave, User
from app.services import club_context, director_brief
from app.services.manager_career import sync_career
from tests.conftest import SessionFactory
from tests.helpers import club_row, import_document, player_row, scan_document

SECTION_KEYS = [
    "situation",
    "problems",
    "actions",
    "recruitment",
    "contract_finance",
    "development",
    "market",
    "avoid",
    "data_trust",
]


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


def _seed(db, save: FmSave, *, user_club: bool = True) -> None:
    import_document(
        db,
        scan_document(
            scan_id=f"v432-{save.id}-{user_club}",
            clubs=[club_row("C1", "Northbridge United", user_club=user_club), club_row("C2", "Kingsport City")],
            players=[player_row("P1", "Zhang Wei", ca=150, pa=170, position="ST", age=22)],
        ),
    )
    db.commit()


def _create(runtime: AgentRuntime, db, save: FmSave) -> AgentTask:
    user = db.scalar(select(User))
    return runtime.create_task(db, user=user, save=save, goal="我的阵容怎么样？", task_type="squad")


def _club(db, save: FmSave, name: str) -> Club:
    return db.query(Club).filter(Club.fm_save_id == save.id, Club.name == name).one()


def _switch(db, save: FmSave, club: Club) -> None:
    ClubResolver(db, save.id).set_user_club(club.id, source="manual")
    db.commit()
    sync_career(db, save.id, trigger="club_switch", source="manual")
    db.commit()


def test_context_build_exposes_identity_and_versions(client, db, save: FmSave) -> None:
    _seed(db, save)

    context = club_context.build(db, save.id)

    assert context["club"]["name"] == "Northbridge United"
    assert context["league"] is not None
    assert context["season"] == "2026/27"
    assert context["game_date"] == "2026-11-01"
    assert context["game_date_source"] == "snapshot"
    assert len(context["context_version"]) == 64
    assert context["career_spell_id"] is not None
    assert context["diagnostics"]["has_baseline"] is True
    assert len(context["data_version"]) == 64

def test_context_version_changes_on_club_switch(client, db, save: FmSave) -> None:
    _seed(db, save)
    before = club_context.context_version(db, save.id)

    _switch(db, save, _club(db, save, "Kingsport City"))
    after = club_context.context_version(db, save.id)

    assert after != before
    context = club_context.build(db, save.id)
    assert context["club"]["name"] == "Kingsport City"
    assert context["context_version"] == after


def test_agent_task_binds_context_and_blocks_after_switch(client, db, save: FmSave) -> None:
    _seed(db, save)
    runtime = _runtime()
    task = _create(runtime, db, save)
    club = _club(db, save, "Northbridge United")
    assert task.context_version and len(task.context_version) == 64
    assert task.club_id == club.id
    assert task.career_spell_id is not None

    _switch(db, save, _club(db, save, "Kingsport City"))
    result = runtime.run(task.id)

    assert result["execution_status"] == "stale_context"
    assert result["error"]["code"] == "AGENT_CONTEXT_STALE"
    db.expire_all()
    row = db.get(AgentTask, task.id)
    assert row is not None
    assert row.status == "stale_context"
    assert row.error_code == "AGENT_CONTEXT_STALE"
    # 旧俱乐部任务不得写入当前 AiReport。
    assert int(db.scalar(select(func.count()).select_from(AiReport)) or 0) == 0


def test_resume_is_blocked_after_context_change(client, db, save: FmSave) -> None:
    _seed(db, save)
    runtime = _runtime()
    task = _create(runtime, db, save)
    task.status = "waiting_approval"
    db.commit()

    _switch(db, save, _club(db, save, "Kingsport City"))
    result = runtime.resume(task.id, decision="approve")

    assert result["execution_status"] == "stale_context"
    db.expire_all()
    assert db.get(AgentTask, task.id).status == "stale_context"


def test_finalize_marks_stale_when_club_changes_mid_run(client, db, save: FmSave, monkeypatch) -> None:
    """发布前校验：执行中切换俱乐部，报告只能留在任务历史，不写当前 AiReport。"""
    _seed(db, save)
    runtime = _runtime()
    task = _create(runtime, db, save)
    original = RuleProvider.plan

    def plan_then_switch(self, *args, **kwargs):
        plan = original(self, *args, **kwargs)
        session = SessionFactory()
        try:
            target = session.query(Club).filter(Club.fm_save_id == save.id, Club.name == "Kingsport City").one()
            ClubResolver(session, save.id).set_user_club(target.id, source="manual")
            session.commit()
            sync_career(session, save.id, trigger="club_switch", source="manual")
            session.commit()
        finally:
            session.close()
        return plan

    monkeypatch.setattr(RuleProvider, "plan", plan_then_switch)

    result = runtime.run(task.id)

    assert result["execution_status"] == "stale_context"
    db.expire_all()
    row = db.get(AgentTask, task.id)
    assert row.status == "stale_context"
    assert row.error_code == "AGENT_CONTEXT_STALE"
    assert row.final_result_json and "stale_context" in row.final_result_json
    assert int(db.scalar(select(func.count()).select_from(AiReport)) or 0) == 0


def test_director_brief_has_nine_sections_with_evidence(client, db, save: FmSave) -> None:
    _seed(db, save)

    brief = director_brief.build(db, save.id)

    assert [section["key"] for section in brief["sections"]] == SECTION_KEYS
    for section in brief["sections"]:
        assert section["title"]
        assert isinstance(section["items"], list)
        assert section["confidence"] in {"none", "low", "medium", "high"}
    situation = brief["sections"][0]
    assert any(item["label"] == "当前俱乐部" for item in situation["items"])
    assert brief["confidence"] in {"low", "medium", "high"}
    assert brief["context"]["club"]["name"] == "Northbridge United"


def test_brief_without_club_reports_unknown_not_zero(client, db, save: FmSave) -> None:
    brief = director_brief.build(db, save.id)

    assert brief["confidence"] == "none"
    assert brief["context"]["club"] is None
    situation = brief["sections"][0]
    club_item = next(item for item in situation["items"] if item["label"] == "当前俱乐部")
    assert club_item["detail"] == "未确认"
    assert any("俱乐部" in gap for gap in situation["gaps"])


def test_context_api_and_brief_api(client, db, save: FmSave) -> None:
    _seed(db, save)

    context = client.get("/api/v1/context/current")
    assert context.status_code == 200
    assert context.json()["club"]["name"] == "Northbridge United"

    brief = client.get("/api/v1/director/brief")
    assert brief.status_code == 200
    assert [section["key"] for section in brief.json()["sections"]] == SECTION_KEYS
