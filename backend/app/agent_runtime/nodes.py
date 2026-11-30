"""Graph 节点实现：只做编排，所有数字来自确定性工具。

每个节点自行打开/关闭数据库 Session，避免把连接放进可持久化的 State；
写操作在节点内提交，LangGraph 只负责状态与 Checkpoint。
"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agents import planner, service as agent_service
from ..agents.tools import ToolCall
from ..analytics import squad as squad_analytics
from ..models import AgentTask, AiReport, AgentMessage, FmSave
from ..services import club_context, game_clock, manager_career
from ..utils import iso, utcnow
from .approval import ApprovalService, current_generation
from .events import TaskEventBus
from .exceptions import ApprovalConsumed, ApprovalInvalid, PlanInvalid, ScopeViolation, ToolFailed
from .model_provider import ModelProvider, ProviderUnavailable, RuleProvider
from .specialists import AGENT_LABEL, SpecialistContext, expand_agents, run_specialists
from .state import (
    CONFIDENCE_HIGH,
    CONFIDENCE_LOW,
    CONFIDENCE_MEDIUM,
    CONFIDENCE_NONE,
    EVIDENCE_INSUFFICIENT,
    EVIDENCE_PENDING,
    EVIDENCE_SUFFICIENT,
    FAILURE_STATUSES,
    STATUS_CANCELLED,
    STATUS_COMPLETED,
    STATUS_FAILED,
    STATUS_RUNNING,
    STATUS_STALE_CONTEXT,
    STATUS_WAITING_APPROVAL,
    AgentTaskState,
    Limits,
    agent_for_tool,
    min_confidence,
)
from .tool_adapter import ToolAdapter

log = logging.getLogger("scoutmind.agent.runtime")


@dataclass
class NodeContext:
    """节点依赖：全部可注入，便于测试使用内存库与 Mock Provider。"""

    session_factory: Callable[[], Session]
    adapter: ToolAdapter
    provider: ModelProvider
    rule_provider: RuleProvider
    events: TaskEventBus
    approvals: ApprovalService
    limits: Limits
    clock: Callable[[], datetime] = utcnow


class AgentNodes:
    """把 State 转换成一串确定性的节点函数。"""

    def __init__(self, context: NodeContext) -> None:
        self.ctx = context
        self._write_cache: dict[str, dict[str, ToolCall]] = {}
        self._lock = threading.Lock()

    # -- 节点：校验 -----------------------------------------------------------------------------
    def validate_scope(self, state: AgentTaskState) -> dict[str, Any]:
        session = self.ctx.session_factory()
        try:
            task = session.get(AgentTask, state.get("task_id") or "")
            if task is None or task.user_id != state.get("user_id") or task.fm_save_id != state.get("save_id"):
                return {"execution_status": STATUS_FAILED, "error": {"code": "AGENT_TASK_NOT_FOUND", "message": "任务不存在"}}
            generation = current_generation(session, task.fm_save_id)
            if task.save_generation is not None and generation is not None and int(task.save_generation) != generation:
                self._emit(
                    session,
                    task.id,
                    "task_failed",
                    {"code": "AGENT_SCOPE_VIOLATION", "message": "存档已切换，任务失效"},
                )
                return {
                    "execution_status": STATUS_FAILED,
                    "error": {"code": "AGENT_SCOPE_VIOLATION", "message": "存档已切换，任务失效"},
                }
            # V4.3.2 Phase 1.3：任务创建时绑定了俱乐部上下文；切换俱乐部/任期后不得继续执行或发布。
            if task.context_version and club_context.is_stale(session, task.fm_save_id, task.context_version):
                message = "执教俱乐部或任务上下文已变化，旧任务结果不作为当前结论"
                task.status = STATUS_STALE_CONTEXT
                task.error_code = "AGENT_CONTEXT_STALE"
                task.error_summary = message
                task.current_step = "上下文已变化"
                task.finished_at = utcnow()
                session.commit()
                self._emit(session, task.id, "task_stale_context", {"code": "AGENT_CONTEXT_STALE", "message": message})
                return {
                    "execution_status": STATUS_STALE_CONTEXT,
                    "error": {"code": "AGENT_CONTEXT_STALE", "message": message},
                    "updated_at": iso(utcnow()),
                }
            task.status = STATUS_RUNNING
            if task.started_at is None:
                task.started_at = utcnow()
            task.current_step = "校验任务范围"
            session.commit()
            self._emit(session, task.id, "task_started", {"task_type": state.get("task_type"), "goal": state.get("user_goal")})
            deadline = time.time() + float(self.ctx.limits.task_timeout_seconds)
            return {
                "execution_status": STATUS_RUNNING,
                "current_step": "校验任务范围",
                "deadline_epoch": deadline,
                "updated_at": iso(utcnow()),
            }
        finally:
            session.close()

    # -- 节点：加载上下文 -----------------------------------------------------------------------
    def load_context(self, state: AgentTaskState) -> dict[str, Any]:
        """读取当前存档的经理/俱乐部/游戏日期。

        缺失时显式标记 ``unknown``/``unresolved`` 并写入 warning：
        * 没有可信游戏日期时 ``game_date`` 为 ``None``，绝不用电脑时间冒充游戏时间；
        * 未确认执教俱乐部时 ``club_identity.status='unresolved'``，阵容类结论自动降级。
        """
        session = self.ctx.session_factory()
        try:
            save = session.get(FmSave, int(state["save_id"]))
            clock = game_clock.resolve(session, int(state["save_id"]))
            club = squad_analytics.user_club(session, int(state["save_id"]))
            manager = manager_career.resolve_manager_identity(session, int(state["save_id"]))
            spell = manager_career.current_spell(session, int(state["save_id"]))
            context_warnings = list(state.get("context_warnings") or [])
            if clock.is_fallback:
                context_warnings.append("当前存档没有可信的游戏日期，依赖时间的结论仅供参考")
            if club is None:
                context_warnings.append("当前存档尚未确认执教俱乐部，阵容与引援结论可能不适用")
            if manager.get("status") != manager_career.MANAGER_KNOWN:
                context_warnings.append("经理身份未知：涉及经理的归因结论标记为 BLOCKED，不做推断")
            club_identity = (
                {
                    "status": "resolved",
                    "club_id": club.id,
                    "uid": club.uid,
                    "name": club.name,
                    "source": save.user_club_source if save else None,
                }
                if club is not None
                else {
                    "status": "unresolved",
                    "club_id": save.user_club_id if save else None,
                    "uid": None,
                    "name": None,
                    "source": "not_confirmed",
                }
            )
            warnings = list(dict.fromkeys([*(state.get("warnings") or []), *context_warnings]))
            self._emit(
                session,
                str(state["task_id"]),
                "context_loaded",
                {
                    "club": club_identity,
                    "manager": manager,
                    "career_spell": spell,
                    "game_date": None if clock.is_fallback else clock.game_date.isoformat(),
                    "source": clock.source,
                    "warnings": context_warnings,
                },
            )
            return {
                "manager_identity": manager,
                "career_spell": spell or {},
                "club_identity": club_identity,
                "game_date": None if clock.is_fallback else clock.game_date.isoformat(),
                "game_date_source": clock.source,
                "context_warnings": context_warnings,
                "warnings": warnings,
                "current_step": "加载存档与俱乐部上下文",
                "updated_at": iso(utcnow()),
            }
        finally:
            session.close()

    # -- 节点：分类 -----------------------------------------------------------------------------
    def classify(self, state: AgentTaskState) -> dict[str, Any]:
        goal = str(state.get("user_goal") or "").strip()
        if not goal:
            return {"execution_status": STATUS_FAILED, "error": {"code": "AGENT_PLAN_INVALID", "message": "任务目标为空"}}
        intent = planner.parse(goal)
        task_type = str(state.get("task_type") or "general")
        if task_type in {"", "general", "auto"}:
            task_type = intent.kind
        from .state import TASK_TYPES

        if task_type not in TASK_TYPES:
            return {
                "execution_status": STATUS_FAILED,
                "error": {"code": "AGENT_PLAN_INVALID", "message": f"未知任务类型：{task_type}"},
            }
        return {
            "task_type": task_type,
            "intent": {
                "kind": intent.kind,
                "position_group": intent.position_group,
                "slot": intent.slot,
                "min_age": intent.min_age,
                "max_age": intent.max_age,
                "instance_id": intent.instance_id,
                "club_id": intent.club_id,
                "transfer_id": intent.transfer_id,
                "budget": intent.budget,
            },
            "current_step": "识别任务类型",
        }

    # -- 节点：规划 -----------------------------------------------------------------------------
    def plan(self, state: AgentTaskState) -> dict[str, Any]:
        goal = str(state.get("user_goal") or "")
        context: dict[str, Any] = {}
        intent = state.get("intent") or {}
        if not intent.get("instance_id") and intent.get("kind") in {"valuation", "similar", "deal", "growth", "compare", "transfer_history"}:
            session = self.ctx.session_factory()
            try:
                resolved = agent_service.resolve_player_instance(session, int(state["save_id"]), goal)
            finally:
                session.close()
            if resolved:
                context["instance_id"] = resolved
                intent["instance_id"] = resolved
        if intent.get("club_id"):
            context["club_id"] = intent["club_id"]
        if intent.get("transfer_id"):
            context["transfer_id"] = intent["transfer_id"]

        reply = None
        degraded: str | None = None
        provider = self.ctx.provider
        if provider.supports_tool_calling:
            try:
                reply = provider.plan(
                    question=goal,
                    tools=self.ctx.adapter.tool_docs(),
                    timeout=self.ctx.limits.model_timeout_seconds,
                    context=context,
                )
            except ProviderUnavailable as exc:
                degraded = str(exc)
                log.warning("provider 不可用，降级为规则规划：%s", exc)
        if reply is None:
            reply = self.ctx.rule_provider.plan(
                question=goal,
                tools=self.ctx.adapter.tool_docs(),
                timeout=self.ctx.limits.model_timeout_seconds,
                context={**context, "fallback_reason": degraded},
            )

        # 补充分析轮：跳过已经成功执行过的同一（工具, 参数），避免重复查询与死循环。
        existing_ok = {
            self.ctx.adapter.fingerprint(str(item.get("tool") or ""), dict(item.get("arguments") or {}))
            for item in (state.get("tool_results") or [])
            if item.get("status") == "ok"
        }
        supplement_round = int(state.get("evidence_attempts") or 0) > 0
        plan: list[dict[str, Any]] = []
        for spec in reply.tool_calls:
            tool = spec.tool
            arguments = dict(spec.arguments or {})
            if supplement_round and self.ctx.adapter.fingerprint(tool, arguments) in existing_ok:
                continue
            plan.append(
                {
                    "step_id": f"{len(plan)}:{tool}",
                    "tool": tool,
                    "arguments": arguments,
                    "agent": agent_for_tool(tool),
                    "reason": spec.reason or "",
                    "status": "pending",
                    "requires_approval": self.ctx.adapter.requires_approval(tool),
                }
            )
        # Phase 3：引援/价格任务自动补一条跨赛季市场基准（只读历史成交，明示不是报价）。
        if (
            not supplement_round
            and str(state.get("task_type") or "") in {"recruitment", "price_stats"}
            and len(plan) < self.ctx.limits.max_tool_calls
            and not any(step["tool"] == "market_baseline" for step in plan)
        ):
            plan.append(
                {
                    "step_id": f"{len(plan)}:market_baseline",
                    "tool": "market_baseline",
                    "arguments": {},
                    "agent": "transfer",
                    "reason": "跨赛季市场基准（参考，不是报价）",
                    "status": "pending",
                    "requires_approval": False,
                }
            )
        pending = [step["step_id"] for step in plan]
        plan_agents: list[str] = []
        for step in plan:
            if step["agent"] not in plan_agents:
                plan_agents.append(step["agent"])
        # 按任务类型补齐协同 Agent（可无独立工具，只做交叉分析），避免「一个工具=一次分析」。
        selected_agents = expand_agents(str(state.get("task_type") or "general"), plan_agents)
        analysis_plan = [
            {
                "agent": agent,
                "steps": [step["step_id"] for step in plan if step["agent"] == agent],
                "objective": next((step["reason"] for step in plan if step["agent"] == agent), "")
                or "协同评审：基于其他 Agent 的真实结果",
            }
            for agent in selected_agents
        ]
        session = self.ctx.session_factory()
        try:
            self._emit(
                session,
                str(state["task_id"]),
                "plan_created",
                {
                    "provider_id": reply.provider_id,
                    "mode": reply.mode,
                    "degraded_reason": reply.degraded_reason,
                    "agents": selected_agents,
                    "supplement_round": int(state.get("evidence_attempts") or 0),
                    "steps": [{"tool": step["tool"], "agent": step["agent"], "reason": step["reason"]} for step in plan],
                },
            )
        finally:
            session.close()
        return {
            "execution_plan": plan,
            "analysis_plan": analysis_plan,
            "selected_agents": selected_agents,
            "approval_required": any(step["requires_approval"] for step in plan),
            "supplement_requested": False,
            "pending_steps": pending,
            "completed_steps": [],
            "tool_results": list(state.get("tool_results") or []),
            "current_step": "生成执行计划",
            "analysis_results": {
                **dict(state.get("analysis_results") or {}),
                "provider_id": reply.provider_id,
                "model_id": reply.model_id,
                "mode": reply.mode,
                "degraded_reason": reply.degraded_reason or degraded,
                "usage": reply.usage,
                "plan_empty": not plan,
            },
            "execution_status": STATUS_RUNNING,
        }

    # -- 节点：校验计划 -------------------------------------------------------------------------
    def validate_plan(self, state: AgentTaskState) -> dict[str, Any]:
        plan = list(state.get("execution_plan") or [])
        if not plan:
            # 补充分析轮没有产生新步骤（例如规则回退给出同一计划）不是失败：
            # 交给交叉验证按“证据不足”降级收尾，绝不再重复执行同一批只读工具。
            if int(state.get("evidence_attempts") or 0) > 0:
                return {"current_step": "补充分析未产生新步骤"}
            return {"execution_status": STATUS_FAILED, "error": {"code": "AGENT_PLAN_INVALID", "message": "没有可执行的计划"}}
        try:
            self.ctx.adapter.assert_plan_size(plan)
            for step in plan:
                self.ctx.adapter.validate(step.get("tool") or "", step.get("arguments") or {})
        except (PlanInvalid, ScopeViolation) as exc:
            return {"execution_status": STATUS_FAILED, "error": exc.as_error()}
        if len(plan) > self.ctx.limits.max_steps:
            return {
                "execution_status": STATUS_FAILED,
                "error": {"code": "AGENT_LIMIT_EXCEEDED", "message": f"计划步数超过上限 {self.ctx.limits.max_steps}"},
            }
        return {"current_step": "校验执行计划"}

    # -- 节点：执行一步 -------------------------------------------------------------------------
    def execute_step(self, state: AgentTaskState) -> dict[str, Any]:
        if self._timed_out(state):
            return self._fail(state, "AGENT_TASK_TIMEOUT", "任务超过时间上限，已停止")
        pending = list(state.get("pending_steps") or [])
        if not pending:
            return {"execution_status": STATUS_RUNNING}
        plan = list(state.get("execution_plan") or [])
        step_id = pending[0]
        step = next((item for item in plan if item.get("step_id") == step_id), None)
        if step is None:
            return self._fail(state, "AGENT_PLAN_INVALID", "计划与待执行步骤不一致")

        session = self.ctx.session_factory()
        try:
            task = session.get(AgentTask, str(state["task_id"]))
            if task is None:
                return self._fail(state, "AGENT_TASK_NOT_FOUND", "任务不存在")
            if task.cancel_requested:
                self._emit(session, task.id, "task_cancelled", {"reason": "用户取消"})
                return {"execution_status": STATUS_CANCELLED, "error": {"code": "AGENT_TASK_CANCELLED", "message": "任务已取消"}}
            self._emit(session, task.id, "step_started", {"step_id": step_id, "tool": step["tool"], "reason": step.get("reason")})
            self._emit(session, task.id, "tool_started", {"tool": step["tool"]})
            try:
                call, reused = self.ctx.adapter.execute(
                    session,
                    int(state["save_id"]),
                    step["tool"],
                    dict(step.get("arguments") or {}),
                    cache=self._cache_for(str(state["task_id"])),
                )
            except ToolFailed as exc:
                # 可恢复的工具失败：同一任务内有限次重试，超过上限才记为失败步骤。
                retry_counts = dict(state.get("retry_counts") or {})
                attempts = int(retry_counts.get(step_id) or 0)
                if attempts < self.ctx.limits.max_tool_retries:
                    retry_counts[step_id] = attempts + 1
                    self._emit(
                        session,
                        task.id,
                        "tool_retry",
                        {
                            "tool": step["tool"],
                            "attempt": attempts + 1,
                            "max_attempts": self.ctx.limits.max_tool_retries,
                            "code": exc.code,
                        },
                    )
                    return {"retry_counts": retry_counts, "current_step": f"重试 {step['tool']}", "updated_at": iso(utcnow())}
                step["status"] = "error"
                step["error"] = exc.as_error()
                self._emit(
                    session,
                    task.id,
                    "tool_completed",
                    {"tool": step["tool"], "status": "error", "code": exc.code, "message": str(exc)},
                )
                return self._advance(
                    state,
                    plan,
                    step,
                    result={"tool": step["tool"], "arguments": step.get("arguments") or {}, "status": "error", "error": exc.as_error()},
                    call=None,
                )
            except (PlanInvalid, ScopeViolation) as exc:
                step["status"] = "error"
                step["error"] = exc.as_error()
                self._emit(
                    session,
                    task.id,
                    "tool_completed",
                    {"tool": step["tool"], "status": "error", "code": exc.code, "message": str(exc)},
                )
                return self._advance(
                    state,
                    plan,
                    step,
                    result={"tool": step["tool"], "arguments": step.get("arguments") or {}, "status": "error", "error": exc.as_error()},
                    call=None,
                )
            payload = call.payload()
            step["status"] = "done"
            self._emit(
                session,
                task.id,
                "tool_completed",
                {"tool": step["tool"], "status": "ok", "summary": payload.get("result_summary"), "reused": reused},
            )
            return self._advance(
                state,
                plan,
                step,
                result={
                    "tool": call.name,
                    "arguments": payload.get("arguments") or {},
                    "summary": payload.get("result_summary"),
                    "warnings": payload.get("warnings") or [],
                    # 报告阶段需要真实候选球员（姓名 / CA / PA / 位置），因此保留工具结果本体。
                    "result": call.result,
                    "status": "ok",
                },
                call=call,
            )
        finally:
            session.close()

    # -- 节点：复核 -----------------------------------------------------------------------------
    def review_results(self, state: AgentTaskState) -> dict[str, Any]:
        if state.get("error"):
            return {"execution_status": STATUS_FAILED}
        if self._timed_out(state):
            return self._fail(state, "AGENT_TASK_TIMEOUT", "任务超过时间上限，已停止")
        session = self.ctx.session_factory()
        try:
            task = session.get(AgentTask, str(state["task_id"]))
            if task is not None and task.cancel_requested:
                self._emit(session, task.id, "task_cancelled", {"reason": "用户取消"})
                return {"execution_status": STATUS_CANCELLED, "error": {"code": "AGENT_TASK_CANCELLED", "message": "任务已取消"}}
        finally:
            session.close()

        plan = list(state.get("execution_plan") or [])
        pending = list(state.get("pending_steps") or [])
        results = list(state.get("tool_results") or [])
        successes = [item for item in results if item.get("status") == "ok"]
        if not pending:
            if not successes:
                if results and all(item.get("status") == "skipped" for item in results):
                    return {
                        "execution_status": STATUS_CANCELLED,
                        "error": {"code": "AGENT_APPROVAL_REJECTED", "message": "写操作被拒绝，任务已安全结束"},
                    }
                return self._fail(state, "AGENT_TOOL_FAILED", "所有工具都执行失败，不能生成回答")
            return {"execution_status": STATUS_RUNNING}
        next_step = next((item for item in plan if item.get("step_id") == pending[0]), None)
        if next_step is None:
            return self._fail(state, "AGENT_PLAN_INVALID", "计划与待执行步骤不一致")
        if next_step.get("requires_approval") and not next_step.get("approved"):
            return {"execution_status": STATUS_WAITING_APPROVAL}
        if int(state.get("step_count") or 0) >= self.ctx.limits.max_steps:
            return self._fail(state, "AGENT_LIMIT_EXCEEDED", f"超过步数上限 {self.ctx.limits.max_steps}")
        if int(state.get("tool_call_count") or 0) >= self.ctx.limits.max_tool_calls:
            if successes:
                return {"execution_status": STATUS_RUNNING, "analysis_results": {**dict(state.get("analysis_results") or {}), "truncated": True}}
            return self._fail(state, "AGENT_LIMIT_EXCEEDED", f"超过工具调用上限 {self.ctx.limits.max_tool_calls}")
        return {"execution_status": STATUS_RUNNING}

    # -- 节点：请求确认 -------------------------------------------------------------------------
    def request_approval(self, state: AgentTaskState) -> dict[str, Any]:
        pending = list(state.get("pending_steps") or [])
        plan = list(state.get("execution_plan") or [])
        step_id = pending[0]
        step = next((item for item in plan if item.get("step_id") == step_id), None)
        if step is None:
            return self._fail(state, "AGENT_PLAN_INVALID", "计划与待执行步骤不一致")

        session = self.ctx.session_factory()
        try:
            task = session.get(AgentTask, str(state["task_id"]))
            if task is None:
                return self._fail(state, "AGENT_TASK_NOT_FOUND", "任务不存在")
            approval = self.ctx.approvals.ensure_pending(
                session,
                task,
                operation_type=str(step["tool"]),
                payload={"step_id": step_id, "tool": step["tool"], "arguments": step.get("arguments") or {}},
                reason=str(step.get("reason") or "该操作会写入持久化记录，需要你确认"),
            )
            task.status = STATUS_WAITING_APPROVAL
            task.current_step = f"等待确认：{step['tool']}"
            session.commit()
            self._emit(
                session,
                task.id,
                "approval_required",
                {
                    "approval_id": approval.id,
                    "operation_type": approval.operation_type,
                    "reason": approval.reason,
                    "expires_at": iso(approval.expires_at),
                },
            )
            self._emit(session, task.id, "task_paused", {"approval_id": approval.id})
            payload_for_ui = {
                "approval_id": approval.id,
                "operation_type": approval.operation_type,
                "reason": approval.reason,
                "expires_at": iso(approval.expires_at),
            }
        finally:
            session.close()

        # LangGraph 在此挂起；恢复时返回用户决策（{"decision": "approve"|"reject"}）。
        from langgraph.types import interrupt

        decision = interrupt(payload_for_ui)
        choice = str((decision or {}).get("decision") if isinstance(decision, dict) else decision or "").strip()
        approvals = list(state.get("approval_requests") or [])

        session = self.ctx.session_factory()
        try:
            task = session.get(AgentTask, str(state["task_id"]))
            if task is not None:
                task.status = STATUS_RUNNING
                session.commit()
                self._emit(session, task.id, "task_resumed", {"approval_id": payload_for_ui["approval_id"], "decision": choice or "reject"})
        finally:
            session.close()

        if choice == "approve":
            step["approved"] = True
            approvals.append({"approval_id": payload_for_ui["approval_id"], "step_id": step_id})
            approved_actions = list(state.get("approved_actions") or [])
            approved_actions.append({"approval_id": payload_for_ui["approval_id"], "step_id": step_id})
            return {
                "execution_status": STATUS_RUNNING,
                "execution_plan": plan,
                "approval_requests": approvals,
                "approved_actions": approved_actions,
                "current_step": f"已确认：{step['tool']}",
            }

        step["status"] = "skipped"
        return self._advance(
            state,
            plan,
            step,
            result={"tool": step["tool"], "arguments": step.get("arguments") or {}, "status": "skipped", "reason": "用户拒绝"},
            call=None,
            status=STATUS_RUNNING,
        )

    # -- 节点：执行已确认的副作用 ---------------------------------------------------------------
    def apply_approved(self, state: AgentTaskState) -> dict[str, Any]:
        pending = list(state.get("pending_steps") or [])
        if not pending:
            return {"execution_status": STATUS_RUNNING}
        plan = list(state.get("execution_plan") or [])
        step_id = pending[0]
        step = next((item for item in plan if item.get("step_id") == step_id), None)
        if step is None:
            return self._fail(state, "AGENT_PLAN_INVALID", "计划与待执行步骤不一致")
        approved = list(state.get("approved_actions") or [])
        approval_id = approved[-1]["approval_id"] if approved else ""
        if step.get("executed_approval") == approval_id:
            return {"execution_status": STATUS_RUNNING}

        session = self.ctx.session_factory()
        try:
            task = session.get(AgentTask, str(state["task_id"]))
            if task is None:
                return self._fail(state, "AGENT_TASK_NOT_FOUND", "任务不存在")
            try:
                record = self.ctx.approvals.get(session, task, approval_id)
                if record.status == "consumed":
                    # 崩溃恢复：确认单已消费说明副作用可能已执行，绝不再写一次。
                    step["status"] = "done"
                    step["executed_approval"] = approval_id
                    self._emit(session, task.id, "tool_completed", {"tool": step["tool"], "status": "ok", "reused": True})
                    return self._advance(
                        state,
                        plan,
                        step,
                        result={
                            "tool": step["tool"],
                            "arguments": step.get("arguments") or {},
                            "summary": "恢复：确认单已消费，跳过重复写入",
                            "status": "ok",
                        },
                        call=None,
                    )
                self.ctx.approvals.consume(session, record)
            except (ApprovalInvalid, ApprovalConsumed) as exc:
                return self._fail(state, exc.code, str(exc))
            try:
                call, reused = self.ctx.adapter.execute(
                    session,
                    int(state["save_id"]),
                    step["tool"],
                    dict(step.get("arguments") or {}),
                    cache=self._cache_for(str(state["task_id"])),
                )
            except (ToolFailed, PlanInvalid, ScopeViolation) as exc:
                step["status"] = "error"
                self._emit(session, task.id, "tool_completed", {"tool": step["tool"], "status": "error", "code": exc.code})
                return self._advance(
                    state,
                    plan,
                    step,
                    result={"tool": step["tool"], "arguments": step.get("arguments") or {}, "status": "error", "error": exc.as_error()},
                    call=None,
                )
            payload = call.payload()
            step["status"] = "done"
            step["executed_approval"] = approval_id
            self._emit(session, task.id, "tool_completed", {"tool": step["tool"], "status": "ok", "summary": payload.get("result_summary"), "reused": reused})
            return self._advance(
                state,
                plan,
                step,
                result={
                    "tool": call.name,
                    "arguments": payload.get("arguments") or {},
                    "summary": payload.get("result_summary"),
                    "warnings": payload.get("warnings") or [],
                    # 报告阶段需要真实候选球员（姓名 / CA / PA / 位置），因此保留工具结果本体。
                    "result": call.result,
                    "status": "ok",
                },
                call=call,
            )
        finally:
            session.close()

    # -- 节点：证据充分性 -----------------------------------------------------------------------
    def assess_evidence(self, state: AgentTaskState) -> dict[str, Any]:
        """判断已收集证据是否足以支撑结论；不足时请求一轮补充分析（有上限）。"""
        if state.get("error"):
            return {"execution_status": STATUS_FAILED}
        results = list(state.get("tool_results") or [])
        successes = [item for item in results if item.get("status") == "ok"]
        if not successes:
            return self._fail(state, "AGENT_TOOL_FAILED", "所有工具都执行失败，不能生成结论")
        empty = all(self._result_is_empty(item.get("result")) for item in successes)
        attempts = int(state.get("evidence_attempts") or 0)
        remaining_tools = self.ctx.limits.max_tool_calls - int(state.get("tool_call_count") or 0)
        can_supplement = empty and attempts < self.ctx.limits.max_evidence_attempts and remaining_tools > 0
        session = self.ctx.session_factory()
        try:
            if can_supplement:
                self._emit(
                    session,
                    str(state["task_id"]),
                    "supplement_requested",
                    {"attempt": attempts + 1, "max_attempts": self.ctx.limits.max_evidence_attempts, "reason": "查询结果为空"},
                )
                return {
                    "evidence_status": EVIDENCE_INSUFFICIENT,
                    "evidence_attempts": attempts + 1,
                    "supplement_requested": True,
                    "current_step": "补充分析数据",
                    "execution_status": STATUS_RUNNING,
                }
            status = EVIDENCE_INSUFFICIENT if empty else EVIDENCE_SUFFICIENT
            self._emit(
                session,
                str(state["task_id"]),
                "evidence_assessed",
                {"status": status, "successes": len(successes), "empty": empty, "attempts": attempts},
            )
            return {
                "evidence_status": status,
                "supplement_requested": False,
                "execution_status": STATUS_RUNNING,
            }
        finally:
            session.close()

    # -- 节点：交叉验证 -------------------------------------------------------------------------
    def cross_validate(self, state: AgentTaskState) -> dict[str, Any]:
        """确定性交叉验证：失败/空结果/降级/上下文缺失都会降低置信度并留下证据链。"""
        if state.get("error"):
            return {"execution_status": STATUS_FAILED}
        session = self.ctx.session_factory()
        try:
            task = session.get(AgentTask, str(state["task_id"]))
            if task is None:
                return self._fail(state, "AGENT_TASK_NOT_FOUND", "任务不存在")
            generation = current_generation(session, task.fm_save_id)
            if task.save_generation is not None and generation is not None and int(task.save_generation) != generation:
                return self._fail(state, "AGENT_SCOPE_VIOLATION", "执行期间存档已切换，结论作废")
            results = list(state.get("tool_results") or [])
            failures = [item for item in results if item.get("status") == "error"]
            skipped = [item for item in results if item.get("status") == "skipped"]
            empties = [item for item in results if item.get("status") == "ok" and self._result_is_empty(item.get("result"))]
            warnings = list(state.get("warnings") or [])
            checks: list[dict[str, Any]] = []
            if failures:
                checks.append({"check": "tool_failures", "status": "warn", "count": len(failures)})
                warnings.append("部分工具执行失败，结论只基于成功的部分")
            if skipped:
                checks.append({"check": "tool_skipped", "status": "warn", "count": len(skipped)})
                warnings.append("部分操作被用户拒绝，相关建议未执行")
            if empties:
                checks.append({"check": "empty_results", "status": "warn", "count": len(empties)})
                warnings.append("部分查询没有返回数据，样本可能不足")
            analysis = dict(state.get("analysis_results") or {})
            if analysis.get("degraded_reason") or analysis.get("mode") == "deterministic":
                checks.append({"check": "deterministic_planner", "status": "info"})
            club = state.get("club_identity") or {}
            if club.get("status") != "resolved" and (state.get("selected_agents") or []) and any(
                agent in {"squad", "transfer"} for agent in state.get("selected_agents") or []
            ):
                checks.append({"check": "club_unresolved", "status": "warn"})
                warnings.append("执教俱乐部未确认，阵容与转会结论需要人工复核")
            level, score = self._confidence(state, failures=failures, empties=empties, skipped=skipped)
            evidence = self._evidence_items(state)
            warnings = list(dict.fromkeys(warnings))
            self._emit(
                session,
                str(state["task_id"]),
                "cross_validated",
                {"checks": checks, "evidence_count": len(evidence), "confidence": level},
            )
            return {
                "evidence": evidence,
                "warnings": warnings,
                "cross_validation": {
                    "checks": checks,
                    "status": "warn" if checks else "pass",
                    "evidence_count": len(evidence),
                },
                "confidence": score,
                "confidence_level": level,
                "execution_status": STATUS_RUNNING,
            }
        finally:
            session.close()

    # -- 节点：专业 Agent 与决策复盘 -------------------------------------------------------------
    def specialist_analysis(self, state: AgentTaskState) -> dict[str, Any]:
        """运行选中的专业 Agent（只分析真实工具结果），再由决策复盘检查冲突与证据。"""
        if state.get("error"):
            return {"execution_status": STATUS_FAILED}
        ctx = SpecialistContext(
            save_id=int(state["save_id"]),
            task_type=str(state.get("task_type") or "general"),
            club_identity=dict(state.get("club_identity") or {}),
            game_date=state.get("game_date"),
            tool_results=list(state.get("tool_results") or []),
            evidence=list(state.get("evidence") or []),
            warnings=list(state.get("warnings") or []),
        )
        reports, review = run_specialists(list(state.get("selected_agents") or []), ctx)

        warnings = list(state.get("warnings") or [])
        for report in reports:
            for gap in (report.get("gaps") or [])[:2]:
                warnings.append(f"{AGENT_LABEL.get(str(report.get('agent')), '专业 Agent')}：{gap}")
        confidence_level = state.get("confidence_level")
        confidence_score = state.get("confidence")
        cap = review.get("confidence_cap")
        if cap:
            confidence_level = min_confidence(confidence_level, str(cap))
            ceiling = 0.30 if cap == "low" else 0.60
            base = float(confidence_score) if isinstance(confidence_score, (int, float)) else 1.0
            confidence_score = round(min(base, ceiling), 2)
            if cap == "low":
                warnings.append("决策复盘发现无法追溯的证据，结论仅作参考")
            else:
                warnings.append("决策复盘发现结论冲突或数据缺口，已降低置信度")
        warnings = list(dict.fromkeys(warnings))

        session = self.ctx.session_factory()
        try:
            self._emit(
                session,
                str(state["task_id"]),
                "analysis_updated",
                {
                    "agents": [report.get("agent") for report in reports],
                    "reviewer_status": review.get("status"),
                    "conflicts": len(review.get("conflicts") or []),
                },
            )
        finally:
            session.close()
        return {
            "specialist_reports": reports,
            "decision_review": review,
            "warnings": warnings,
            "confidence": confidence_score,
            "confidence_level": confidence_level,
            "execution_status": STATUS_RUNNING,
        }

    # -- 节点：生成报告 -------------------------------------------------------------------------
    def finalize_report(self, state: AgentTaskState) -> dict[str, Any]:
        results = [item for item in (state.get("tool_results") or []) if item.get("status") == "ok"]
        calls = [
            ToolCall(
                name=str(item.get("tool")),
                arguments=dict(item.get("arguments") or {}),
                result=dict(item.get("result") or {}),
                summary=str(item.get("summary") or ""),
                warnings=list(item.get("warnings") or []),
            )
            for item in results
        ]
        if not calls:
            return self._fail(state, "AGENT_TOOL_FAILED", "没有可用的工具结果，无法生成报告")
        analysis = dict(state.get("analysis_results") or {})
        mode = "llm-planned" if analysis.get("mode") == "llm-planned" else "deterministic"

        session = self.ctx.session_factory()
        try:
            task = session.get(AgentTask, str(state["task_id"]))
            stale_reason: str | None = None
            live_context_version: str | None = None
            if task is not None and task.context_version:
                live_context_version = club_context.context_version(session, task.fm_save_id)
                if live_context_version != task.context_version:
                    stale_reason = "任务绑定的俱乐部上下文已变化（俱乐部/任期/存档代次），结果仅保留为历史"
            report = agent_service.compose_tool_answer(
                session,
                int(state["save_id"]),
                str(state.get("user_goal") or ""),
                calls,
                mode=mode,
                fallback_reason=analysis.get("degraded_reason"),
            )
            report["task"] = {
                "task_type": state.get("task_type"),
                "provider_id": analysis.get("provider_id"),
                "model_id": analysis.get("model_id"),
                "step_count": state.get("step_count"),
                "tool_call_count": state.get("tool_call_count"),
                "truncated": bool(analysis.get("truncated")),
            }
            # V4.3：结论置信度取「计算层置信度」与「编排层证据置信度」的较低者，并附完整证据链。
            final_level = min_confidence(str(report.get("confidence") or CONFIDENCE_NONE), state.get("confidence_level"))
            evidence = list(state.get("evidence") or [])
            warnings = list(state.get("warnings") or [])
            # V4.3 Phase 5：任务绑定的经理区间必须仍是当前区间，否则结论基于旧俱乐部，不得冒充当前建议。
            bound_spell_id = (state.get("career_spell") or {}).get("id")
            live_spell = manager_career.current_spell(session, int(state["save_id"]))
            if bound_spell_id is not None and (live_spell is None or live_spell.get("id") != bound_spell_id):
                warnings.append("任务执行期间执教俱乐部已变更，本报告基于旧俱乐部，请重新分析")
                final_level = min_confidence(final_level, CONFIDENCE_LOW)
            if stale_reason:
                warnings.append(stale_reason)
                final_level = min_confidence(final_level, CONFIDENCE_LOW)
            warnings = list(dict.fromkeys(warnings))
            report["orchestrator"] = {
                "manager_identity": state.get("manager_identity") or {},
                "career_spell": (state.get("career_spell") or {}) if stale_reason else (live_spell or state.get("career_spell") or {}),
                "club_identity": state.get("club_identity") or {},
                "game_date": state.get("game_date"),
                "game_date_source": state.get("game_date_source"),
                "context_version": task.context_version if task is not None else None,
                "live_context_version": live_context_version,
                "data_version": task.data_version if task is not None else None,
                "stale_context": bool(stale_reason),
                "analysis_plan": state.get("analysis_plan") or [],
                "selected_agents": state.get("selected_agents") or [],
                "evidence": evidence,
                "warnings": warnings,
                "confidence_level": final_level,
                "confidence_score": state.get("confidence"),
                "evidence_status": state.get("evidence_status") or EVIDENCE_PENDING,
                "approval_required": bool(state.get("approval_required")),
                "cross_validation": state.get("cross_validation") or {},
                "specialists": state.get("specialist_reports") or [],
                "decision_review": state.get("decision_review") or {},
            }
            report["confidence"] = final_level
            report["specialists"] = state.get("specialist_reports") or []
            report["decision_review"] = state.get("decision_review") or {}
            final_recommendation = {
                "summary": str(report.get("conclusion") or ""),
                "confidence_level": final_level,
                "selected_agents": list(state.get("selected_agents") or []),
                "reviewer_status": (state.get("decision_review") or {}).get("status"),
                "evidence_keys": [item.get("key") for item in evidence],
                "warnings": warnings,
            }
            report["final_recommendation"] = final_recommendation
            if stale_reason:
                report["stale_context"] = {
                    "stale": True,
                    "reason": stale_reason,
                    "bound_context_version": task.context_version if task is not None else None,
                    "live_context_version": live_context_version,
                }
            if task is not None and stale_reason:
                # 旧俱乐部报告保留在 final_result_json 作为历史，但不写入当前 AiReport/会话，
                # 避免 A 俱乐部的旧任务覆盖 B 俱乐部的分析结果。
                task.status = STATUS_STALE_CONTEXT
                task.error_code = "AGENT_CONTEXT_STALE"
                task.error_summary = stale_reason
                task.current_step = "上下文已变化"
                task.finished_at = utcnow()
                # 终止状态与报告必须同一事务落库：否则轮询会先看到 completed/stale 而读不到报告。
                task.final_result_json = json.dumps(report, ensure_ascii=False, default=str)
                session.commit()
                self._emit(
                    session,
                    task.id,
                    "task_stale_context",
                    {"code": "AGENT_CONTEXT_STALE", "message": stale_reason},
                )
            elif task is not None:
                task.status = STATUS_COMPLETED
                task.current_step = "生成报告"
                # 终止状态与报告必须同一事务落库：否则轮询会先看到 completed 而读不到报告。
                task.final_result_json = json.dumps(report, ensure_ascii=False, default=str)
                session.add(
                    AiReport(
                        fm_save_id=task.fm_save_id,
                        conversation_id=task.conversation_id,
                        question=task.user_goal,
                        answer=str(report.get("conclusion") or ""),
                        reliability_json=json.dumps(report.get("reliability") or {}, ensure_ascii=False, default=str),
                        citations_json=json.dumps(report.get("citations") or [], ensure_ascii=False, default=str),
                        tool_calls_json=json.dumps([call.payload() for call in calls], ensure_ascii=False, default=str),
                    )
                )
                if task.conversation_id:
                    session.add(
                        AgentMessage(
                            conversation_id=task.conversation_id,
                            role="assistant",
                            content=str(report.get("conclusion") or ""),
                            answer_json=json.dumps(report, ensure_ascii=False, default=str),
                            tool_calls_json=json.dumps([call.payload() for call in calls], ensure_ascii=False, default=str),
                        )
                    )
                session.commit()
                self._emit(
                    session,
                    task.id,
                    "task_completed",
                    {
                        "mode": mode,
                        "steps": len(results),
                        "conclusion": str(report.get("conclusion") or "")[:300],
                    },
                )
                # V4.3 Phase 6：建议 → 采纳 → 结果 的闭环从这里开始；记录失败不影响报告。
                try:
                    from ..services.decision_learning import record_from_task

                    record_from_task(session, task, report)
                except Exception:  # noqa: BLE001 - 决策追踪是旁路能力
                    session.rollback()
            return {
                "execution_status": STATUS_STALE_CONTEXT if stale_reason else STATUS_COMPLETED,
                "final_report": report,
                "final_recommendation": final_recommendation,
                "confidence_level": final_level,
                "warnings": warnings,
                "error": {"code": "AGENT_CONTEXT_STALE", "message": stale_reason} if stale_reason else None,
                "current_step": "上下文已变化" if stale_reason else "生成报告",
                "updated_at": iso(utcnow()),
            }
        finally:
            session.close()

    # -- 节点：失败 -----------------------------------------------------------------------------
    def fail(self, state: AgentTaskState) -> dict[str, Any]:
        error = state.get("error") or {"code": "AGENT_RUNTIME_ERROR", "message": "任务失败"}
        stale = error.get("code") == "AGENT_CONTEXT_STALE" or state.get("execution_status") == STATUS_STALE_CONTEXT
        status = STATUS_STALE_CONTEXT if stale else STATUS_FAILED
        session = self.ctx.session_factory()
        try:
            task = session.get(AgentTask, str(state.get("task_id") or ""))
            if task is not None:
                task.status = status
                task.error_code = str(error.get("code"))[:64]
                task.error_summary = str(error.get("message"))[:1000]
                session.commit()
                self._emit(session, task.id, "task_stale_context" if stale else "task_failed", error)
        finally:
            session.close()
        return {"execution_status": status, "error": error}

    # -- 条件边 ---------------------------------------------------------------------------------
    def route_after_scope(self, state: AgentTaskState) -> str:
        return "fail" if state.get("execution_status") in FAILURE_STATUSES else "load_context"

    def route_after_plan(self, state: AgentTaskState) -> str:
        return "fail" if state.get("execution_status") in FAILURE_STATUSES else "validate_plan"

    def route_after_validate_plan(self, state: AgentTaskState) -> str:
        if state.get("execution_status") in FAILURE_STATUSES:
            return "fail"
        if not state.get("execution_plan"):
            return "cross_validate"
        return "review_results"

    def route_after_review(self, state: AgentTaskState) -> str:
        status = state.get("execution_status")
        if status in FAILURE_STATUSES:
            return "fail"
        if status == STATUS_CANCELLED:
            return "cancelled"
        pending = list(state.get("pending_steps") or [])
        if not pending:
            return "assess"
        plan = list(state.get("execution_plan") or [])
        next_step = next((item for item in plan if item.get("step_id") == pending[0]), None)
        if next_step is not None and next_step.get("requires_approval") and not next_step.get("approved"):
            return "approval_required"
        return "continue"

    def route_after_assess(self, state: AgentTaskState) -> str:
        if state.get("execution_status") in FAILURE_STATUSES:
            return "fail"
        if state.get("supplement_requested"):
            return "supplement"
        return "cross_validate"

    def route_after_cross(self, state: AgentTaskState) -> str:
        return "fail" if state.get("execution_status") in FAILURE_STATUSES else "specialist_analysis"

    def route_after_approval(self, state: AgentTaskState) -> str:
        if state.get("execution_status") in FAILURE_STATUSES:
            return "fail"
        pending = list(state.get("pending_steps") or [])
        plan = list(state.get("execution_plan") or [])
        next_step = next((item for item in plan if item.get("step_id") == (pending[0] if pending else "")), None)
        if next_step is not None and next_step.get("approved") and next_step.get("status") == "pending":
            return "apply_approved"
        return "continue"

    # -- 内部工具 -------------------------------------------------------------------------------
    @staticmethod
    def _result_is_empty(result: Any) -> bool:
        """判断工具结果是否“没有数据”；只认明确为 0 的计数或空列表，缺失字段不算空。"""
        if not isinstance(result, dict):
            return False
        for key in ("total", "count", "sample_size", "squad_size", "deals", "matches", "matched"):
            value = result.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool) and value == 0:
                return True
        for key in ("items", "rows", "players", "results", "candidates", "sections", "deals"):
            value = result.get(key)
            if isinstance(value, (list, tuple)) and len(value) == 0:
                return True
        return False

    def _confidence(
        self,
        state: AgentTaskState,
        *,
        failures: list[dict[str, Any]],
        empties: list[dict[str, Any]],
        skipped: list[dict[str, Any]],
    ) -> tuple[str, float]:
        """确定性置信度：每类证据缺口扣固定分值，等级阈值公开可审计。"""
        score = 1.0
        if failures:
            score -= 0.35
        if empties:
            score -= 0.30
        if skipped:
            score -= 0.20
        if state.get("game_date_source") == "system_clock_fallback":
            score -= 0.10
        club = state.get("club_identity") or {}
        agents = state.get("selected_agents") or []
        if club.get("status") != "resolved" and any(agent in {"squad", "transfer"} for agent in agents):
            score -= 0.20
        if (state.get("analysis_results") or {}).get("mode") == "deterministic":
            score -= 0.05
        score = round(max(0.0, score), 2)
        if score >= 0.75:
            level = CONFIDENCE_HIGH
        elif score >= 0.5:
            level = CONFIDENCE_MEDIUM
        elif score > 0:
            level = CONFIDENCE_LOW
        else:
            level = CONFIDENCE_NONE
        return level, score

    @staticmethod
    def _evidence_items(state: AgentTaskState) -> list[dict[str, Any]]:
        """证据链：上下文 + 每次工具调用；只保留摘要，避免把巨型结果塞进状态。"""
        club = state.get("club_identity") or {}
        items: list[dict[str, Any]] = [
            {
                "key": "context:save",
                "kind": "context",
                "save_id": state.get("save_id"),
                "club_status": club.get("status"),
                "club_id": club.get("club_id"),
                "game_date": state.get("game_date"),
                "game_date_source": state.get("game_date_source"),
                "reliability": "fact" if state.get("game_date") else "partial",
            }
        ]
        for index, item in enumerate(state.get("tool_results") or []):
            status = str(item.get("status") or "")
            tool = item.get("plan_tool") or item.get("tool")
            items.append(
                {
                    "key": f"tool:{index}:{tool}",
                    "kind": "tool_result",
                    "tool": tool,
                    "arguments": item.get("arguments") or {},
                    "status": status,
                    "summary": item.get("summary") or "",
                    "save_id": state.get("save_id"),
                    "reliability": "fact" if status == "ok" else "unavailable",
                }
            )
        return items

    def _advance(
        self,
        state: AgentTaskState,
        plan: list[dict[str, Any]],
        step: dict[str, Any],
        *,
        result: dict[str, Any],
        call: ToolCall | None,
        status: str = STATUS_RUNNING,
    ) -> dict[str, Any]:
        pending = [item for item in (state.get("pending_steps") or []) if item != step["step_id"]]
        completed = list(state.get("completed_steps") or [])
        completed.append(step["step_id"])
        results = list(state.get("tool_results") or [])
        # ``plan_tool`` 保留计划里的工具名（``tool`` 可能是内部函数名），供专业 Agent 归类。
        result = {**result, "plan_tool": step.get("tool")}
        results.append(result)
        step_count = int(state.get("step_count") or 0) + 1
        tool_call_count = int(state.get("tool_call_count") or 0) + (1 if call is not None else 0)
        analysis = dict(state.get("analysis_results") or {})
        if call is not None:
            analysis["last_tool"] = call.name
        return {
            "execution_plan": plan,
            "pending_steps": pending,
            "completed_steps": completed,
            "tool_results": results,
            "approved_actions": list(state.get("approved_actions") or []),
            "step_count": step_count,
            "tool_call_count": tool_call_count,
            "analysis_results": analysis,
            "execution_status": status,
            "current_step": f"执行 {step['tool']}",
            "updated_at": iso(utcnow()),
        }

    def _fail(self, state: AgentTaskState, code: str, message: str) -> dict[str, Any]:
        return {
            "execution_status": STATUS_FAILED,
            "error": {"code": code, "message": message},
            "updated_at": iso(utcnow()),
        }

    def _timed_out(self, state: AgentTaskState) -> bool:
        deadline = state.get("deadline_epoch")
        try:
            return bool(deadline) and time.time() > float(deadline)
        except (TypeError, ValueError):
            return False

    def _emit(self, session: Session, task_id: str, event_type: str, payload: dict[str, Any] | None = None) -> None:
        self.ctx.events.append(session, task_id, event_type, payload)

    def _cache_for(self, task_id: str) -> dict[str, ToolCall]:
        with self._lock:
            return self._write_cache.setdefault(task_id, {})
