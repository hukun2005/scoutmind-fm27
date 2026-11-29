"""V4.3 Phase 2：专业 Agent 与决策复盘（确定性分析层）。

设计边界（对应任务书 §五 与 §十五）：

* **不做第二套工具层**：本模块不访问数据库、不发请求，只分析 Runtime 已经通过
  ``ToolAdapter`` 真实执行得到的工具结果；因此每个结论都能回指到具体工具调用。
* **缺失数据不当零**：字段缺失时不给 0、不给默认值，而是写入 ``gaps`` 并降低置信度。
* **不虚构球员/价格**：所有球员名、金额都直接取自工具结果；本模块只做归类、对比与一致性检查。
* Agent 是否独立进程由部署决定：这里采用同进程模块化 Agent，避免多 Agent 协作拖慢普通页面。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

#: 展示名（前端与报告可直接使用）。
AGENT_LABEL = {
    "squad": "阵容分析师",
    "transfer": "转会分析师",
    "scout": "球探",
    "tactical": "战术分析师",
    "financial": "财务分析师",
    "development": "发展分析师",
    "reviewer": "决策复盘",
}

#: 任务类型 → 必须参与的专业 Agent（协同角色可以没有独立工具，只做交叉分析）。
TASK_AGENT_BUNDLES: dict[str, tuple[str, ...]] = {
    "squad": ("squad", "tactical", "financial", "development"),
    "depth": ("squad", "tactical"),
    "recruitment": ("squad", "transfer", "scout", "financial"),
    "valuation": ("transfer", "financial", "scout"),
    "similar": ("transfer", "scout"),
    "price_stats": ("transfer",),
    "deal": ("transfer", "financial", "scout"),
    "growth": ("development", "scout"),
    "compare": ("scout", "squad"),
    "transfer_history": ("transfer", "financial"),
    "club_profile": ("transfer", "financial"),
    "scout": ("scout", "development"),
}

MAX_FINDINGS = 12
MAX_GAPS = 8


def expand_agents(task_type: str, plan_agents: list[str]) -> list[str]:
    """按任务类型补齐协同 Agent；保持计划里的顺序，不重复。"""
    merged = [agent for agent in plan_agents if agent in AGENT_LABEL and agent != "reviewer"]
    for agent in TASK_AGENT_BUNDLES.get(task_type, ()):
        if agent not in merged:
            merged.append(agent)
    return merged


@dataclass(frozen=True)
class SpecialistContext:
    """专业 Agent 的唯一输入：当前存档上下文 + 已执行工具结果 + 证据链。"""

    save_id: int
    task_type: str
    club_identity: dict[str, Any]
    game_date: str | None
    tool_results: list[dict[str, Any]]
    evidence: list[dict[str, Any]]
    warnings: list[str]

    @property
    def evidence_keys(self) -> set[str]:
        return {str(item.get("key")) for item in self.evidence if item.get("key")}


def _tool_name(item: dict[str, Any]) -> str:
    return str(item.get("plan_tool") or item.get("tool") or "")


def _dedupe(values: list[str]) -> list[str]:
    return list(dict.fromkeys(str(value) for value in values if str(value).strip()))


def _number(value: Any) -> float | int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    return None


class _Specialist:
    """专业 Agent 基类：只归类真实工具结果，不新增数据访问。"""

    role = ""
    tools: tuple[str, ...] = ()

    def extract(self, data: dict[str, Any]) -> dict[str, Any]:  # pragma: no cover - 子类覆盖
        return {}

    def analyze(self, ctx: SpecialistContext) -> dict[str, Any]:
        matches = [(index, item) for index, item in enumerate(ctx.tool_results) if _tool_name(item) in self.tools]
        findings: list[dict[str, Any]] = []
        gaps: list[str] = []
        executed: list[str] = []
        for index, item in matches:
            name = _tool_name(item)
            executed.append(name)
            if item.get("status") != "ok":
                gaps.append(f"{name} 未成功执行，相关判断缺少数据")
                continue
            data = item.get("result")
            if not isinstance(data, dict):
                gaps.append(f"{name} 没有可解析的结果")
                continue
            for key, value in self.extract(data).items():
                if value is None:
                    continue
                findings.append(
                    {
                        "key": key,
                        "value": value,
                        "evidence": f"tool:{index}:{name}",
                        "reliability": "fact",
                    }
                )
            gaps.extend(str(warning) for warning in (item.get("warnings") or []))
        if not matches:
            gaps.append(f"本轮未执行{AGENT_LABEL.get(self.role, self.role)}相关工具")
        status = "ok" if findings else ("partial" if matches else "unavailable")
        return {
            "agent": self.role,
            "label": AGENT_LABEL.get(self.role, self.role),
            "status": status,
            "tools": executed,
            "findings": findings[:MAX_FINDINGS],
            "gaps": _dedupe(gaps)[:MAX_GAPS],
        }


class SquadAnalyst(_Specialist):
    """阵容结构：人数、评分、年龄、合同风险与最薄弱位置。"""

    role = "squad"
    tools = ("squad_overview", "position_depth", "player_evaluation")

    def extract(self, data: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        club = data.get("club")
        if isinstance(club, dict) and club.get("name"):
            result["club_name"] = club["name"]
        if _number(data.get("squad_size")) is not None:
            result["squad_size"] = data["squad_size"]
        if _number(data.get("score")) is not None:
            result["squad_score"] = data["score"]
        contracts = data.get("contracts")
        if isinstance(contracts, dict) and _number(contracts.get("at_risk_count")) is not None:
            result["contracts_at_risk"] = contracts["at_risk_count"]
        age = data.get("age_structure")
        if isinstance(age, dict) and _number(age.get("average_age")) is not None:
            result["average_age"] = age["average_age"]
        weakness = data.get("weakness")
        if isinstance(weakness, list) and weakness:
            slots = [str(item.get("slot_name")) for item in weakness[:3] if isinstance(item, dict) and item.get("slot_name")]
            if slots:
                result["weakest_slots"] = slots
        depth = data.get("depth")
        if isinstance(depth, list) and depth:
            shortages = [
                str(item.get("slot_name"))
                for item in depth
                if isinstance(item, dict) and item.get("status") in {"short", "critical", "empty"}
            ]
            if shortages:
                result["depth_shortages"] = shortages[:5]
        return result


class TransferAnalyst(_Specialist):
    """转会市场：价格分位、样本量、估值区间与报价方案；历史价格只作参考。"""

    role = "transfer"
    tools = (
        "transfer_price_stats",
        "market_baseline",
        "transfer_valuation",
        "recruitment_recommend",
        "transfer_opportunities",
        "simulate_transfer",
        "purchase_offers",
        "sale_offers",
        "loan_offers",
        "club_transfer_history",
        "club_transfer_intelligence",
        "transfer_strategy_cases",
        "transfer_roi",
    )

    def extract(self, data: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        if _number(data.get("sample_size")) is not None:
            result["sample_size"] = data["sample_size"]
        for key in ("median", "p25", "p75"):
            if _number(data.get(key)) is not None:
                result[f"price_{key}"] = data[key]
        if _number(data.get("total")) is not None:
            result["candidate_total"] = data["total"]
        if _number(data.get("low")) is not None or _number(data.get("high")) is not None:
            result["valuation_range"] = [data.get("low"), data.get("high")]
            result["valuation_confidence"] = data.get("confidence")
            result["valuation_insufficient_sample"] = bool(data.get("insufficient_sample"))
        offers = data.get("offers")
        if isinstance(offers, list) and offers:
            result["offer_types"] = [
                str(item.get("offer_type")) for item in offers[:5] if isinstance(item, dict) and item.get("offer_type")
            ]
            committed = [
                item.get("total_committed")
                for item in offers
                if isinstance(item, dict) and _number(item.get("total_committed")) is not None
            ]
            if committed:
                result["offer_committed_max"] = max(float(value) for value in committed)  # type: ignore[arg-type]
        budget = data.get("budget")
        if isinstance(budget, dict):
            result["budget_provided"] = bool(budget.get("provided"))
            if _number(budget.get("value")) is not None:
                result["budget_value"] = budget["value"]
            if data.get("budget_status"):
                result["budget_status"] = data.get("budget_status")
        if data.get("baseline_source"):
            result["market_baseline_source"] = data["baseline_source"]
        if data.get("current_season"):
            result["market_current_season"] = data["current_season"]
        if _number(data.get("fee_coverage")) is not None:
            result["market_fee_coverage"] = data["fee_coverage"]
        if data.get("not_a_quote"):
            result["market_is_reference_only"] = True
        items = data.get("items")
        if isinstance(items, list):
            result["returned_candidates"] = len(items)
        return result


class ScoutAgent(_Specialist):
    """球员搜索与筛选：候选名单、球员画像与转会轨迹。"""

    role = "scout"
    tools = ("search_players", "transfer_targets", "player_profile", "player_transfer_history", "career_timeline")

    def extract(self, data: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        if _number(data.get("total")) is not None:
            result["candidate_total"] = data["total"]
        items = data.get("items") or data.get("players")
        if isinstance(items, list) and items:
            names = [str(item.get("name")) for item in items[:5] if isinstance(item, dict) and item.get("name")]
            if names:
                result["candidate_names"] = names
        player = data.get("player")
        if isinstance(player, dict):
            for key in ("name", "position", "age"):
                if player.get(key) is not None:
                    result[f"player_{key}"] = player[key]
            if _number(player.get("ca")) is not None:
                result["player_ca"] = player["ca"]
            if _number(player.get("pa")) is not None:
                result["player_pa"] = player["pa"]
        history = data.get("history")
        if isinstance(history, list):
            result["history_entries"] = len(history)
        return result


class TacticalAnalyst(_Specialist):
    """战术与阵容适配：使用当前战术模板与位置深度判断结构冲突。"""

    role = "tactical"
    tools = ("squad_overview", "player_profile", "position_depth")

    def extract(self, data: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        profile = data.get("profile")
        if isinstance(profile, dict):
            if profile.get("name"):
                result["tactical_profile"] = profile["name"]
            if profile.get("key"):
                result["tactical_profile_key"] = profile["key"]
            weights = profile.get("weights")
            if isinstance(weights, dict) and weights:
                heaviest = max(weights.items(), key=lambda item: float(item[1]))[0]
                result["heaviest_weight"] = heaviest
        depth = data.get("depth")
        if isinstance(depth, list) and depth:
            result["depth_slots"] = [
                {"slot": item.get("slot_name"), "count": item.get("count"), "status": item.get("status")}
                for item in depth[:8]
                if isinstance(item, dict)
            ]
        player = data.get("player")
        if isinstance(player, dict) and player.get("position"):
            result["player_position"] = player["position"]
        return result


class FinancialAnalyst(_Specialist):
    """财务与合同风险：预算可用性、合同期限、工资与条款；预算未知时明确标注。"""

    role = "financial"
    tools = (
        "club_financial_context",
        "transfer_contract",
        "transfer_clauses",
        "record_negotiation",
        "negotiation_review",
        "purchase_offers",
        "sale_offers",
    )

    def extract(self, data: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        if "available" in data:
            result["budget_available"] = bool(data.get("available"))
            if data.get("reason"):
                result["budget_reason"] = data.get("reason")
        for key in ("transfer_budget", "wage_budget", "annual_wage", "remaining_months", "contract_end"):
            value = data.get(key)
            if value is not None:
                result[f"contract_{key}" if key in {"remaining_months", "contract_end"} else key] = value
        contract = data.get("contract")
        if isinstance(contract, dict):
            for key in ("contract_end", "remaining_months", "annual_wage"):
                if contract.get(key) is not None:
                    result[f"contract_{key}"] = contract[key]
        clauses = data.get("clauses")
        if isinstance(clauses, list):
            result["clause_count"] = len(clauses)
        budget = data.get("budget")
        if isinstance(budget, dict) and _number(budget.get("value")) is not None:
            result["budget_value"] = budget["value"]
        offers = data.get("offers")
        if isinstance(offers, list) and offers:
            wages = [
                item.get("wage_impact")
                for item in offers
                if isinstance(item, dict) and _number(item.get("wage_impact")) is not None
            ]
            if wages:
                result["max_wage_impact"] = max(float(value) for value in wages)  # type: ignore[arg-type]
        return result


class DevelopmentAnalyst(_Specialist):
    """球员发展：成长速率、快照数量与潜力判断；不把预测当真实潜力。"""

    role = "development"
    tools = ("player_growth", "player_forecast")

    def extract(self, data: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        points = data.get("points")
        if isinstance(points, list):
            result["growth_snapshots"] = len(points)
        rates = data.get("rates")
        if isinstance(rates, dict) and _number(rates.get("overall_per_month")) is not None:
            result["growth_per_month"] = rates["overall_per_month"]
        outlook = data.get("outlook")
        if isinstance(outlook, dict):
            if outlook.get("label"):
                result["outlook_label"] = outlook["label"]
            if outlook.get("confidence"):
                result["outlook_confidence"] = outlook["confidence"]
        return result


SPECIALISTS: dict[str, _Specialist] = {
    "squad": SquadAnalyst(),
    "transfer": TransferAnalyst(),
    "scout": ScoutAgent(),
    "tactical": TacticalAnalyst(),
    "financial": FinancialAnalyst(),
    "development": DevelopmentAnalyst(),
}


class DecisionReviewer:
    """检查专业 Agent 的结果：真实数据、上下文、冲突、预算与历史/当前隔离。"""

    role = "reviewer"

    def review(self, reports: list[dict[str, Any]], ctx: SpecialistContext) -> dict[str, Any]:
        checks: list[dict[str, Any]] = []
        conflicts: list[dict[str, Any]] = []
        blocking = False

        unavailable = [report["agent"] for report in reports if report.get("status") == "unavailable"]
        if unavailable:
            checks.append({"check": "agents_without_data", "status": "warn", "agents": unavailable})

        # 同一指标被不同 Agent 给出不同值 → 结论冲突，必须降置信度。
        seen: dict[str, dict[str, Any]] = {}
        for report in reports:
            for finding in report.get("findings") or []:
                key = str(finding.get("key"))
                previous = seen.get(key)
                if previous is not None and previous.get("value") != finding.get("value"):
                    conflicts.append(
                        {
                            "code": "conflicting_values",
                            "key": key,
                            "values": [previous.get("value"), finding.get("value")],
                            "agents": [previous.get("agent"), report.get("agent")],
                        }
                    )
                seen.setdefault(key, {**finding, "agent": report.get("agent")})

        # 证据必须可追溯：finding 的 evidence 键必须真实存在于证据链。
        for report in reports:
            for finding in report.get("findings") or []:
                if finding.get("evidence") not in ctx.evidence_keys:
                    blocking = True
                    conflicts.append(
                        {
                            "code": "unverified_evidence",
                            "key": finding.get("key"),
                            "evidence": finding.get("evidence"),
                        }
                    )

        # 历史价格只能作参考，不能冒充当前报价。
        tool_names = {_tool_name(item) for item in ctx.tool_results}
        has_history_price = "transfer_price_stats" in tool_names
        has_current_offer = bool(tool_names & {"simulate_transfer", "purchase_offers", "sale_offers"})
        if has_history_price and not has_current_offer:
            checks.append({"check": "historical_reference_only", "status": "info"})

        # 预算限制：报价总额超过已知预算时标记冲突，不隐藏。
        for item in ctx.tool_results:
            if _tool_name(item) != "purchase_offers" or item.get("status") != "ok":
                continue
            data = item.get("result")
            if not isinstance(data, dict):
                continue
            budget = data.get("budget") if isinstance(data.get("budget"), dict) else {}
            budget_value = _number((budget or {}).get("value"))
            if budget_value is None:
                continue
            for offer in data.get("offers") or []:
                committed = _number(offer.get("total_committed")) if isinstance(offer, dict) else None
                if committed is not None and committed > float(budget_value):
                    conflicts.append(
                        {
                            "code": "budget_exceeded",
                            "offer_type": offer.get("offer_type"),
                            "total_committed": committed,
                            "budget": budget_value,
                        }
                    )

        # 俱乐部上下文：未确认执教俱乐部时，阵容/转会结论必须人工复核。
        club = ctx.club_identity or {}
        if club.get("status") != "resolved" and any(
            agent in {"squad", "transfer"} for agent in [report.get("agent") for report in reports]
        ):
            checks.append({"check": "club_unresolved", "status": "warn"})

        status = "blocked" if blocking else ("warn" if conflicts or checks else "pass")
        confidence_cap = "low" if blocking else ("medium" if conflicts else None)
        summary = {
            "pass": "专业 Agent 结论一致，证据链完整",
            "warn": "专业 Agent 存在数据缺口或结论差异，已降低置信度",
            "blocked": "存在无法追溯的证据，拒绝给出确定性结论",
        }[status]
        return {
            "agent": self.role,
            "label": AGENT_LABEL["reviewer"],
            "status": status,
            "checks": checks,
            "conflicts": conflicts,
            "confidence_cap": confidence_cap,
            "summary": summary,
        }


def run_specialists(selected_agents: list[str], ctx: SpecialistContext) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """按选中的角色运行专业 Agent，再交给决策复盘；顺序稳定，便于测试与审计。"""
    reports = [SPECIALISTS[agent].analyze(ctx) for agent in selected_agents if agent in SPECIALISTS]
    review = DecisionReviewer().review(reports, ctx)
    return reports, review
