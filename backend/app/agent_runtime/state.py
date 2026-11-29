"""Agent 任务的类型化 State 与硬限制。

State 只保存可 JSON 序列化的业务字段：身份字段由服务端写入，模型与前端都不能覆盖；
API Key、原始存档、Traceback 一律不进入 State。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, TypedDict

from ..config import settings
from ..utils import utcnow

#: 执行状态机。``waiting_approval`` 与 ``paused`` 是可由用户恢复的中断态。
STATUS_QUEUED = "queued"
STATUS_RUNNING = "running"
STATUS_WAITING_APPROVAL = "waiting_approval"
STATUS_PAUSED = "paused"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"
#: V4.3.2：任务绑定的俱乐部上下文已失效（切换俱乐部/任期/存档代次），结果保留为历史但不作为当前结论。
STATUS_STALE_CONTEXT = "stale_context"

ACTIVE_STATUSES = frozenset({STATUS_QUEUED, STATUS_RUNNING, STATUS_WAITING_APPROVAL, STATUS_PAUSED})
TERMINAL_STATUSES = frozenset({STATUS_COMPLETED, STATUS_FAILED, STATUS_CANCELLED, STATUS_STALE_CONTEXT})
#: 需要结束图的失败类状态；``stale_context`` 与 ``failed`` 一样跳转到 fail 节点。
FAILURE_STATUSES = frozenset({STATUS_FAILED, STATUS_STALE_CONTEXT})

#: 证据充分性（V4.3）：由 ``assess_evidence`` 节点写入，驱动「补充数据或重新分析」条件边。
EVIDENCE_PENDING = "pending"
EVIDENCE_SUFFICIENT = "sufficient"
EVIDENCE_INSUFFICIENT = "insufficient"

#: 置信度等级；数字仅用于比较，不对外当作概率展示。
CONFIDENCE_NONE = "none"
CONFIDENCE_LOW = "low"
CONFIDENCE_MEDIUM = "medium"
CONFIDENCE_HIGH = "high"
CONFIDENCE_RANK = {CONFIDENCE_NONE: 0, CONFIDENCE_LOW: 1, CONFIDENCE_MEDIUM: 2, CONFIDENCE_HIGH: 3}


def min_confidence(*levels: str | None) -> str:
    """取最低置信度：任一环节证据不足，整体结论都不得高于该环节。"""
    known = [level for level in levels if level in CONFIDENCE_RANK]
    if not known:
        return CONFIDENCE_NONE
    return min(known, key=lambda level: CONFIDENCE_RANK[level])


#: 专业 Agent 角色（Phase 1 只做计划归属与展示，Phase 2 再实现子图）。
AGENT_ROLES = ("squad", "transfer", "scout", "tactical", "financial", "development", "reviewer")

#: 工具 → 负责的专业 Agent；未列出的工具归入 general，由导演节点直接处理。
TOOL_AGENT_MAP = {
    "squad_overview": "squad",
    "position_depth": "squad",
    "player_evaluation": "squad",
    "recruitment_recommend": "transfer",
    "transfer_targets": "scout",
    "transfer_opportunities": "transfer",
    "transfer_price_stats": "transfer",
    "market_baseline": "transfer",
    "transfer_valuation": "transfer",
    "simulate_transfer": "transfer",
    "purchase_offers": "transfer",
    "sale_offers": "transfer",
    "loan_offers": "transfer",
    "club_transfer_history": "transfer",
    "club_transfer_intelligence": "transfer",
    "transfer_strategy_cases": "transfer",
    "transfer_roi": "transfer",
    "search_players": "scout",
    "player_profile": "scout",
    "player_transfer_history": "scout",
    "career_timeline": "scout",
    "player_growth": "development",
    "player_forecast": "development",
    "transfer_contract": "financial",
    "transfer_clauses": "financial",
    "club_financial_context": "financial",
    "record_negotiation": "financial",
    "negotiation_review": "financial",
}


def agent_for_tool(tool: str) -> str:
    """工具归属的专业 Agent；未知工具返回 ``general``。"""
    return TOOL_AGENT_MAP.get(str(tool), "general")


#: 任务类型：规则分类器的输出之一，前端只用于展示分组。
TASK_TYPES = frozenset(
    {
        "general",
        "scout",
        "squad",
        "depth",
        "recruitment",
        "valuation",
        "price_stats",
        "similar",
        "growth",
        "compare",
        "transfer_history",
        "club_profile",
        "deal",
    }
)


class AgentTaskState(TypedDict, total=False):
    """一次 Agent 任务的完整状态（LangGraph checkpoint 的持久化对象）。"""

    # 身份：服务端注入，模型不可写
    task_id: str
    thread_id: str
    user_id: int
    save_id: int
    save_generation: int | None
    # V4.3 上下文：由 ``load_context`` 从当前存档解析，绝不跨存档/跨俱乐部复用
    manager_identity: dict[str, Any]
    career_spell: dict[str, Any]
    club_identity: dict[str, Any]
    game_date: str | None
    game_date_source: str | None
    context_warnings: list[str]
    # 任务
    task_type: str
    user_goal: str
    intent: dict[str, Any]
    analysis_plan: list[dict[str, Any]]
    selected_agents: list[str]
    execution_plan: list[dict[str, Any]]
    current_step: str
    completed_steps: list[str]
    pending_steps: list[str]
    tool_results: list[dict[str, Any]]
    analysis_results: dict[str, Any]
    # V4.3 证据与结论：每条结论都能追溯到工具调用与上下文
    evidence: list[dict[str, Any]]
    warnings: list[str]
    confidence: float | None
    confidence_level: str
    evidence_status: str
    evidence_attempts: int
    supplement_requested: bool
    cross_validation: dict[str, Any]
    specialist_reports: list[dict[str, Any]]
    decision_review: dict[str, Any]
    final_recommendation: dict[str, Any] | None
    approval_required: bool
    approval_requests: list[dict[str, Any]]
    approved_actions: list[dict[str, Any]]
    execution_status: str
    error: dict[str, Any] | None
    final_report: dict[str, Any] | None
    # 控制
    step_count: int
    tool_call_count: int
    retry_counts: dict[str, int]
    deadline_epoch: float | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class Limits:
    """一次 Runtime 的硬限制；默认来自 settings，测试可注入更小的值。"""

    max_steps: int = 8
    max_tool_calls: int = 5
    task_timeout_seconds: int = 120
    model_timeout_seconds: float = 30.0
    tool_timeout_seconds: int = 10
    max_concurrent_tasks: int = 2
    event_buffer: int = 200
    approval_ttl_seconds: int = 600
    max_tool_retries: int = 2
    max_evidence_attempts: int = 1

    @classmethod
    def from_settings(cls) -> Limits:
        return cls(
            max_steps=settings.agent_max_steps,
            max_tool_calls=settings.agent_max_tool_calls,
            task_timeout_seconds=settings.agent_task_timeout_seconds,
            model_timeout_seconds=settings.agent_model_timeout_seconds,
            tool_timeout_seconds=settings.agent_tool_timeout_seconds,
            max_concurrent_tasks=settings.agent_max_concurrent_tasks,
            event_buffer=settings.agent_event_buffer,
            approval_ttl_seconds=settings.agent_approval_ttl_seconds,
            max_tool_retries=settings.agent_max_tool_retries,
            max_evidence_attempts=settings.agent_max_evidence_attempts,
        )


def now_iso() -> str:
    """统一的 UTC ISO 时间戳。"""
    return utcnow().isoformat()


def new_state(
    *,
    task_id: str,
    thread_id: str,
    user_id: int,
    save_id: int,
    save_generation: int | None,
    task_type: str,
    user_goal: str,
) -> AgentTaskState:
    """构造刚创建的任务状态；所有集合字段显式初始化，避免 checkpoint 合并时出现 None。"""
    stamp = now_iso()
    return AgentTaskState(
        task_id=task_id,
        thread_id=thread_id,
        user_id=user_id,
        save_id=save_id,
        save_generation=save_generation,
        manager_identity={},
        career_spell={},
        club_identity={},
        game_date=None,
        game_date_source=None,
        context_warnings=[],
        task_type=task_type,
        user_goal=user_goal,
        intent={},
        analysis_plan=[],
        selected_agents=[],
        execution_plan=[],
        current_step="",
        completed_steps=[],
        pending_steps=[],
        tool_results=[],
        analysis_results={},
        evidence=[],
        warnings=[],
        confidence=None,
        confidence_level=CONFIDENCE_NONE,
        evidence_status=EVIDENCE_PENDING,
        evidence_attempts=0,
        supplement_requested=False,
        cross_validation={},
        specialist_reports=[],
        decision_review={},
        final_recommendation=None,
        approval_required=False,
        approval_requests=[],
        approved_actions=[],
        execution_status=STATUS_QUEUED,
        error=None,
        final_report=None,
        step_count=0,
        tool_call_count=0,
        retry_counts={},
        deadline_epoch=None,
        created_at=stamp,
        updated_at=stamp,
    )


def state_from_task(task: Any) -> AgentTaskState:
    """从数据库任务行恢复初始状态（重启恢复/断线重连）。"""
    import json

    report = None
    if getattr(task, "final_result_json", None):
        try:
            report = json.loads(task.final_result_json)
        except json.JSONDecodeError:
            report = None
    state = new_state(
        task_id=task.id,
        thread_id=task.thread_id,
        user_id=task.user_id,
        save_id=task.fm_save_id,
        save_generation=task.save_generation,
        task_type=task.task_type,
        user_goal=task.user_goal,
    )
    state["execution_status"] = task.status
    state["step_count"] = int(task.step_count or 0)
    state["tool_call_count"] = int(task.tool_call_count or 0)
    state["final_report"] = report
    if task.error_code:
        state["error"] = {"code": task.error_code, "message": task.error_summary or ""}
    return state


def progress_of(state: AgentTaskState) -> int:
    """按已完成步骤占比计算 0-100 进度；没有计划时保持 0。"""
    plan = state.get("execution_plan") or []
    if not plan:
        return 0
    done = len(state.get("completed_steps") or [])
    return max(0, min(100, int(round(done * 100 / len(plan)))))
