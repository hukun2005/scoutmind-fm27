"""Deterministic tools the decision assistant may call.

Every number that reaches an answer must come from one of these functions. They wrap the analytics layer and return
plain JSON-serialisable data plus a one-line summary that is shown in the UI's tool-call log.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from sqlalchemy.orm import Session

from ..analytics.players import PlayerFilter, history, list_players, player_profile
from ..analytics.scoring import evaluate_player
from ..analytics.transfers import (
    TransferFilter,
    club_transfer_profile,
    fetch_transfers,
    similar_transfers,
    transfer_price_stats,
)
from ..analytics.valuation import estimate_value
from ..services.market_knowledge import market_baseline


@dataclass
class ToolCall:
    """One executed tool call, recorded for the UI and for regression tests."""

    name: str
    arguments: dict[str, object]
    result: dict[str, object]
    summary: str
    warnings: list[str] = field(default_factory=list)

    def payload(self) -> dict[str, object]:
        """Serialize the call for ``agent_messages.tool_calls_json``."""
        return {
            "name": self.name,
            "arguments": self.arguments,
            "result_summary": self.summary,
            "warnings": self.warnings,
        }


def search_players(session: Session, save_id: int, filters: dict[str, object] | None = None, limit: int = 20) -> ToolCall:
    """``search_players`` — filter the player database by position, age, ability, value and club."""
    data = filters or {}
    player_filter = PlayerFilter(
        query=_str(data.get("query")),
        position=_str(data.get("position")),
        position_group=_str(data.get("position_group")),
        min_age=_int(data.get("min_age")),
        max_age=_int(data.get("max_age")),
        min_ca=_int(data.get("min_ca")),
        min_pa=_int(data.get("min_pa")),
        max_value=_int(data.get("max_value")),
        max_wage=_int(data.get("max_wage")),
        club_id=_int(data.get("club_id")),
        watchlist_only=bool(data.get("watchlist_only", False)),
        sort=_str(data.get("sort")) or "-ca",
    )
    result = list_players(session, save_id, player_filter, limit=limit, offset=0)
    return ToolCall(
        "search_players",
        {**data, "limit": limit},
        result,  # type: ignore[arg-type]
        f"命中 {result['total']} 名球员，返回前 {len(result['items'])} 条",
    )


def get_player_profile(session: Session, instance_id: int) -> ToolCall:
    """``get_player_profile`` — the current profile, data completeness and watchlist tags."""
    profile = player_profile(session, instance_id)
    summary = profile["summary"]
    return ToolCall(
        "get_player_profile",
        {"instance_id": instance_id},
        profile,  # type: ignore[arg-type]
        f"{summary.get('name')}：CA {summary.get('ca')} / PA {summary.get('pa')}，完整度 {summary.get('data_completeness')}",
    )


def get_player_history(session: Session, instance_id: int, from_date: date | None = None, to_date: date | None = None) -> ToolCall:
    """``get_player_history`` — snapshot timeline used for growth curves."""
    data = history(session, instance_id, from_date, to_date)
    return ToolCall(
        "get_player_history",
        {"instance_id": instance_id, "from": from_date.isoformat() if from_date else None, "to": to_date.isoformat() if to_date else None},
        data,  # type: ignore[arg-type]
        f"{len(data['points'])} 个历史快照",
    )


def find_similar_transfers(session: Session, instance_id: int, limit: int = 20) -> ToolCall:
    """``find_similar_transfers`` — weighted comparable completed transfers."""
    outcome = similar_transfers(session, instance_id, limit=limit)
    result = {
        "target": outcome.target,
        "items": outcome.items,
        "effective_weights": outcome.effective_weights,
        "missing_fields": outcome.missing_fields,
        "data_gaps": outcome.data_gaps,
        "sample_size": outcome.sample_size,
    }
    return ToolCall(
        "find_similar_transfers",
        {"instance_id": instance_id, "limit": limit},
        result,
        f"找到 {outcome.sample_size} 笔相似成交",
        warnings=list(outcome.data_gaps),
    )


def get_transfer_price_stats(session: Session, save_id: int, criteria: dict[str, object] | None = None) -> ToolCall:
    """``get_transfer_price_stats`` — median/quartiles with coverage and exclusions."""
    data = criteria or {}
    filters = TransferFilter(
        position_group=_str(data.get("position_group")),
        min_age=_int(data.get("min_age")),
        max_age=_int(data.get("max_age")),
        min_ca=_int(data.get("min_ca")),
        max_ca=_int(data.get("max_ca")),
        from_date=_date(data.get("from_date")),
        to_date=_date(data.get("to_date")),
        league=_str(data.get("league")),
    )
    stats = transfer_price_stats(session, save_id, filters)
    summary = (
        f"{stats['sample_size']} 笔成交，中位数 {_money(stats['median'])}"
        if stats["sample_size"]
        else "没有满足条件的成交样本"
    )
    return ToolCall(
        "get_transfer_price_stats",
        {**data},
        stats,
        str(summary),
        warnings=list(stats.get("warnings", [])),
    )


def get_market_baseline(session: Session, save_id: int, criteria: dict[str, object] | None = None) -> ToolCall:
    """``get_market_baseline`` — 跨赛季/跨存档市场基准（只读历史成交，不是当前报价）。"""
    data = criteria or {}
    market = market_baseline(session, save_id, data)
    if market["sample_size"]:
        summary = (
            f"{market['sample_size']} 笔{market['baseline_label']}成交，中位数 {_money(market['median'])}"
            "（参考，不是报价）"
        )
    else:
        summary = "历史市场没有可用成交样本"
    return ToolCall(
        "get_market_baseline",
        {**data},
        market,
        str(summary),
        warnings=list(market.get("warnings", [])),
    )


def get_club_transfer_profile(session: Session, club_id: int) -> ToolCall:
    """``get_club_transfer_profile`` — buy/sell behaviour of one club."""
    profile = club_transfer_profile(session, club_id)
    bought = profile["bought"]
    sold = profile["sold"]
    return ToolCall(
        "get_club_transfer_profile",
        {"club_id": club_id},
        profile,
        f"{profile['name']}：买入 {bought['count']} 笔 / 卖出 {sold['count']} 笔",
        warnings=list(profile.get("warnings", [])),
    )


def estimate_transfer_value(session: Session, instance_id: int) -> ToolCall:
    """``estimate_transfer_value`` — comparable-transfer valuation range."""
    result = estimate_value(session, instance_id)
    if result["insufficient_sample"]:
        summary = f"样本仅 {result['sample_size']} 笔，拒绝给出精确估值"
    else:
        summary = f"估值区间 {_money(result['low'])} – {_money(result['high'])}（样本 {result['sample_size']}）"
    return ToolCall(
        "estimate_transfer_value",
        {"instance_id": instance_id},
        result,
        summary,
        warnings=list(result.get("warnings", [])),
    )


def simulate_transfer_offer(
    session: Session, instance_id: int, budget: float | None = None, installments: int = 3
) -> ToolCall:
    """``simulate_transfer_offer`` — opening bid, target price and walk-away price from the valuation range.

    The simulation only rearranges the valuation numbers; it never invents a market price when the sample is small.
    """
    valuation = estimate_value(session, instance_id)
    if valuation["insufficient_sample"]:
        return ToolCall(
            "simulate_transfer_offer",
            {"instance_id": instance_id, "budget": budget, "installments": installments},
            {"instance_id": instance_id, "insufficient_sample": True, "valuation": valuation},
            "估值样本不足，拒绝给出报价建议",
            warnings=list(valuation.get("warnings", [])),
        )
    low = float(valuation["low"] or 0)
    mid = float(valuation["mid"] or 0)
    high = float(valuation["high"] or 0)
    opening = round(mid * 0.85, 2)
    walk_away = high
    warnings: list[str] = []
    if budget is not None and budget < mid:
        warnings.append("预算低于估值中位数，可能需要分期或出售球员腾出空间")
        walk_away = min(high, budget)
    schedule = [round(opening / max(installments, 1), 2) for _ in range(max(installments, 1))]
    result = {
        "instance_id": instance_id,
        "currency": valuation["currency"],
        "opening_bid": opening,
        "target_price": mid,
        "walk_away_price": walk_away,
        "budget": budget,
        "installments": installments,
        "installment_schedule": schedule,
        "valuation": valuation,
        "sample_size": valuation["sample_size"],
        "insufficient_sample": False,
    }
    return ToolCall(
        "simulate_transfer_offer",
        {"instance_id": instance_id, "budget": budget, "installments": installments},
        result,
        f"首报 {_money(opening)}，目标 {_money(mid)}，上限 {_money(walk_away)}",
        warnings=warnings,
    )


def analyze_own_club_deal(session: Session, transfer_id: int) -> ToolCall:
    """``analyze_own_club_deal`` — review one completed transfer against the market for its age and role."""
    transfer = next((row for row in fetch_transfers(session, _save_of_transfer(session, transfer_id), TransferFilter(status="all")) if row.id == transfer_id), None)
    if transfer is None:
        raise ValueError("transfer not found")
    if transfer.effective_fee is None:
        return ToolCall(
            "analyze_own_club_deal",
            {"transfer_id": transfer_id},
            {"transfer_id": transfer_id, "insufficient_data": True},
            "该交易没有金额，无法复盘",
            warnings=["成交金额缺失"],
        )
    filters = TransferFilter(
        position_group=None,
        min_age=max((transfer.player_age_at_transfer or 18) - 2, 14),
        max_age=(transfer.player_age_at_transfer or 18) + 2,
        min_ca=max((transfer.player_ca_at_transfer or 100) - 20, 0),
        max_ca=(transfer.player_ca_at_transfer or 100) + 20,
        from_date=date(transfer.transfer_date.year - 2, 1, 1),
    )
    stats = transfer_price_stats(session, transfer.fm_save_id, filters)
    values = [
        row.effective_fee
        for row in fetch_transfers(session, transfer.fm_save_id, filters)
        if row.effective_fee is not None and row.id != transfer.id
    ]
    cheaper = sum(1 for value in values if value is not None and value < float(transfer.effective_fee))
    percentile = round(cheaper / len(values), 4) if values else None
    result = {
        "transfer_id": transfer.id,
        "player_name": transfer.player_name,
        "effective_fee": transfer.effective_fee,
        "market_median": stats["median"],
        "market_p25": stats["p25"],
        "market_p75": stats["p75"],
        "comparables": stats["sample_size"],
        "fee_percentile": percentile,
        "verdict": _verdict(percentile),
        "stats": stats,
    }
    return ToolCall(
        "analyze_own_club_deal",
        {"transfer_id": transfer_id},
        result,
        f"{transfer.player_name} 成交 {_money(transfer.effective_fee)}，处于同类样本第 {percentile:.0%} 分位"
        if percentile is not None
        else f"{transfer.player_name} 成交 {_money(transfer.effective_fee)}，缺少同类样本",
        warnings=list(stats.get("warnings", [])),
    )


def evaluate_role(session: Session, instance_id: int, role_key: str) -> ToolCall:
    """Extra tool used by the scouting screen: role score with component breakdown."""
    result = evaluate_player(session, instance_id, role_key)
    return ToolCall(
        "evaluate_role",
        {"instance_id": instance_id, "role_key": role_key},
        result,  # type: ignore[arg-type]
        f"{result['role_name']} 评分 {result['score']}（覆盖 {result['coverage']:.0%}）",
    )


TOOL_NAMES = (
    "get_squad_overview",
    "get_player_profile",
    "search_players",
    "evaluate_player",
    "compare_players",
    "analyze_position_depth",
    "find_transfer_targets",
    "analyze_transfer_history",
    "get_player_growth_history",
    "generate_recruitment_report",
    "get_player_history",
    "find_similar_transfers",
    "get_transfer_price_stats",
    "get_club_transfer_profile",
    "estimate_transfer_value",
    "simulate_transfer_offer",
    "analyze_own_club_deal",
    "evaluate_role",
    "get_player_contract",
    "get_player_transfer_history",
    "get_club_transfer_history",
    "get_transfer_clauses",
    "get_club_financial_context",
    "calculate_transfer_valuation",
    "generate_purchase_offers",
    "generate_sale_offers",
    "generate_loan_offers",
    "get_transfer_opportunities",
    "get_transfer_strategy_cases",
    "record_negotiation_event",
    "review_negotiation",
    "get_global_transfer_market",
    "get_transfer_window_history",
    "get_transfer_clause_history",
    "get_player_transfer_affordability",
    "get_budget_aware_recommendations",
    "compare_transfer_structures",
    "get_transfer_learning_evidence",
    "get_learning_quality",
)


def get_squad_overview(session: Session, save_id: int, profile: str | None = None) -> ToolCall:
    """``get_squad_overview`` — squad score, depth, contracts and planning signals for the managed club."""
    from ..analytics.squad import squad_overview

    result = squad_overview(session, save_id, profile_key=profile)
    club = result.get("club")
    score = result.get("score")
    return ToolCall(
        "get_squad_overview",
        {"save_id": save_id, "profile": profile},
        result,  # type: ignore[arg-type]
        f"{club['name'] if club else '无俱乐部'}：阵容评分 {score if score is not None else '—'}，"
        f"阵容人数 {result.get('squad_size')}",
        warnings=[str(item) for item in result.get("data_gaps", [])],  # type: ignore[union-attr]
    )


def analyze_position_depth(session: Session, save_id: int) -> ToolCall:
    """``analyze_position_depth`` — per-slot depth with the ranked weaknesses."""
    from ..analytics.squad import position_depth, roster, squad_weakness

    players = roster(session, save_id)
    depth = position_depth(players)
    weakness = squad_weakness(depth)
    return ToolCall(
        "analyze_position_depth",
        {"save_id": save_id},
        {"depth": depth, "weakness": weakness, "squad_size": len(players)},
        f"最薄弱位置：{weakness[0]['slot_name']}（缺口评分 {weakness[0]['severity']}）" if weakness else "没有位置数据",
    )


def evaluate_player(session: Session, save_id: int, instance_id: int) -> ToolCall:
    """``evaluate_player`` — six-dimensional player score with strengths, risks and cost estimate."""
    from ..analytics.recruitment import player_score

    result = player_score(session, save_id, instance_id)
    player = result["player"]
    assert isinstance(player, dict)
    return ToolCall(
        "evaluate_player",
        {"save_id": save_id, "instance_id": instance_id},
        result,
        f"{player['name']}：综合评分 {result['score']}，强项 {', '.join(str(item) for item in result['strengths'][:2]) or '—'}",
    )


def compare_players(session: Session, save_id: int, instance_ids: list[int]) -> ToolCall:
    """``compare_players`` — score several players with identical weights."""
    from ..analytics.recruitment import compare_players as compare

    result = compare(session, save_id, instance_ids)
    return ToolCall(
        "compare_players",
        {"save_id": save_id, "instance_ids": instance_ids},
        result,
        f"比较 {result['compared']} 名球员，可比维度 {len(result['shared_dimensions'])} 项",
    )


def find_transfer_targets(
    session: Session,
    save_id: int,
    slot: str | None = None,
    min_age: int | None = None,
    max_age: int | None = None,
    max_value: int | None = None,
    limit: int = 10,
) -> ToolCall:
    """``find_transfer_targets`` — ranked candidates for one slot within budget and age limits."""
    from ..analytics.recruitment import search_recruitment

    result = search_recruitment(
        session,
        save_id,
        slot=slot,
        min_age=min_age,
        max_age=max_age,
        max_value=max_value,
        limit=limit,
    )
    return ToolCall(
        "find_transfer_targets",
        {"save_id": save_id, "slot": slot, "min_age": min_age, "max_age": max_age, "max_value": max_value},
        result,
        f"{result['total']} 名候选，返回前 {len(result['items'])} 名",
        warnings=[str(item) for item in result.get("data_gaps", [])][:5],  # type: ignore[union-attr]
    )


def analyze_transfer_history(session: Session, save_id: int, club_id: int | None = None) -> ToolCall:
    """``analyze_transfer_history`` — own-club deal review plus the transaction taxonomy summary."""
    from ..analytics.deals import transaction_summary, transfer_review

    review = transfer_review(session, save_id, club_id)
    summary = transaction_summary(session, save_id)
    result = {"review": review, "categories": summary}
    club = review.get("club")
    deals = review.get("summary")
    detail = f"{deals['deals']} 笔交易，其中 {deals['profitable']} 笔已升值" if isinstance(deals, dict) else "没有可复盘的交易"
    return ToolCall(
        "analyze_transfer_history",
        {"save_id": save_id, "club_id": club_id},
        result,
        f"{club['name'] if club else '本队'}：{detail}",
    )


def get_player_growth_history(session: Session, instance_id: int) -> ToolCall:
    """``get_player_growth_history`` — growth timeline, rate, advice and outlook band."""
    from ..analytics.development import growth_profile

    result = growth_profile(session, instance_id)
    player = result["player"]
    assert isinstance(player, dict)
    outlook = result["outlook"]
    assert isinstance(outlook, dict)
    return ToolCall(
        "get_player_growth_history",
        {"instance_id": instance_id},
        result,
        f"{player['name']}：{len(result['points'])} 个快照，月均成长 {result['rates']['overall_per_month']}，"  # type: ignore[index]
        f"潜力判断「{outlook['label']}」",
        warnings=[str(item) for item in result.get("data_gaps", [])],  # type: ignore[union-attr]
    )


def generate_recruitment_report(
    session: Session,
    save_id: int,
    slot: str | None = None,
    budget: int | None = None,
    limit: int = 5,
) -> ToolCall:
    """``generate_recruitment_report`` — shortlist with reasons, cost and risks for one slot."""
    from ..analytics.recruitment import build_shortlist

    result = build_shortlist(
        session,
        save_id,
        name=f"{slot or '全位置'}引援方案",
        slot=slot,
        budget=budget,
        limit=limit,
        persist=False,
    )
    top = result["items"][0] if result["items"] else None
    return ToolCall(
        "generate_recruitment_report",
        {"save_id": save_id, "slot": slot, "budget": budget},
        result,
        f"生成 {len(result['items'])} 名候选" + (f"，首选 {top['player']['name']}（{top['score']}）" if top else ""),
        warnings=[str(item) for item in result.get("data_gaps", [])][:5],  # type: ignore[union-attr]
    )


def _verdict(percentile: float | None) -> str:
    if percentile is None:
        return "unknown"
    if percentile <= 0.25:
        return "低价买入"
    if percentile >= 0.75:
        return "高价买入"
    return "价格合理"


def _save_of_transfer(session: Session, transfer_id: int) -> int:
    from ..models import Transfer

    transfer = session.get(Transfer, transfer_id)
    if transfer is None:
        raise ValueError("transfer not found")
    return transfer.fm_save_id


def _str(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return None


def _date(value: object) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _money(value: object) -> str:
    if value is None:
        return "—"
    amount = float(value)
    if abs(amount) >= 100_000_000:
        return f"{amount / 100_000_000:.2f} 亿"
    if abs(amount) >= 10_000:
        return f"{amount / 10_000:.0f} 万"
    return f"{amount:.0f}"


# ---------------------------------------------------------------------------
# V3.3.2-05 AI Transfer Director 工具
#
# 这些工具只调用 services.transfer_director 的确定性计算；AI 不生成金额。
# 所有工具在入口校验球员/谈判属于传入 save_id，越权直接抛 ValueError。
# ---------------------------------------------------------------------------

def _director():
    from ..services import transfer_director

    return transfer_director


def _instance_in_save(session: Session, save_id: int, instance_id: int):
    from ..models import PlayerInstance

    instance = session.get(PlayerInstance, instance_id)
    if instance is None or instance.fm_save_id != save_id:
        raise ValueError("球员不存在或不属于当前存档")
    return instance


def get_player_contract(session: Session, save_id: int, instance_id: int) -> ToolCall:
    """``get_player_contract`` — 真实合同字段；缺失字段明确列为 unknown。"""
    director = _director()
    instance = _instance_in_save(session, save_id, instance_id)
    context = director.player_transfer_context(session, instance)
    contract = context["contract"]
    summary = (
        f"周薪 {_money(contract['wage'])}，合同到期 {contract['contract_end'] or '未知'}，"
        f"剩余 {contract['remaining_months'] if contract['remaining_months'] is not None else '未知'} 个月"
    )
    return ToolCall(
        name="get_player_contract",
        arguments={"instance_id": instance_id},
        result=contract,
        summary=summary,
        warnings=list(contract.get("warnings") or []),
    )


def get_player_transfer_history(session: Session, save_id: int, instance_id: int, limit: int = 20) -> ToolCall:
    """``get_player_transfer_history`` — 该球员在当前存档的历史转会。"""
    director = _director()
    instance = _instance_in_save(session, save_id, instance_id)
    rows = director._transfer_rows(session, save_id, instance.id, limit=limit)
    warnings = [] if rows else ["当前存档没有该球员的转会记录；没有记录不代表没有发生过转会"]
    return ToolCall(
        name="get_player_transfer_history",
        arguments={"instance_id": instance_id, "limit": limit},
        result={"items": rows, "total": len(rows)},
        summary=f"找到 {len(rows)} 笔转会记录",
        warnings=warnings,
    )


def get_club_transfer_history(session: Session, save_id: int, club_id: int) -> ToolCall:
    """``get_club_transfer_history`` — 俱乐部买卖/租借/未来/取消汇总。"""
    director = _director()
    summary_data = director.club_transfer_summary(session, save_id, club_id)
    return ToolCall(
        name="get_club_transfer_history",
        arguments={"club_id": club_id},
        result=summary_data,
        summary=f"买入 {summary_data['purchases']} 笔、卖出 {summary_data['sales']} 笔",
        warnings=[summary_data["warning"]] if summary_data.get("warning") else [],
    )


def get_transfer_clauses(session: Session, save_id: int, instance_id: int) -> ToolCall:
    """``get_transfer_clauses`` — 已导入/已确认的分期、浮动、二转、买断条款。"""
    director = _director()
    instance = _instance_in_save(session, save_id, instance_id)
    clauses = director._clauses(session, save_id, instance.id)
    warnings = [] if clauses else ["当前没有可验证的条款记录；未知条款不等于没有条款"]
    return ToolCall(
        name="get_transfer_clauses",
        arguments={"instance_id": instance_id},
        result={"items": clauses, "total": len(clauses)},
        summary=f"找到 {len(clauses)} 条条款",
        warnings=warnings,
    )


def get_club_financial_context(session: Session, save_id: int) -> ToolCall:
    """``get_club_financial_context`` — 预算来源不存在时明确返回不可用。"""
    from ..models import FmSave

    save = session.get(FmSave, save_id)
    return ToolCall(
        name="get_club_financial_context",
        arguments={},
        result={
            "available": False,
            "user_club_id": save.user_club_id if save else None,
            "transfer_budget": None,
            "wage_budget": None,
            "reason": "当前数据源不提供转会预算与工资预算；不要假设预算数字",
        },
        summary="未获取可靠预算数据",
        warnings=["当前未获取可靠预算数据，报价方案不包含预算可行性保证"],
    )


def calculate_transfer_valuation(session: Session, save_id: int, instance_id: int) -> ToolCall:
    """``calculate_transfer_valuation`` — 复用确定性估值；样本不足拒绝给区间。"""
    director = _director()
    _instance_in_save(session, save_id, instance_id)
    valuation = director.valuation_summary(session, instance_id)
    if valuation["insufficient_sample"]:
        summary = f"可比成交仅 {valuation['sample_size']} 笔，拒绝给出估值区间"
    else:
        summary = f"估值 {_money(valuation['low'])} – {_money(valuation['high'])}（{valuation['confidence']}）"
    return ToolCall(
        name="calculate_transfer_valuation",
        arguments={"instance_id": instance_id},
        result=valuation,
        summary=summary,
        warnings=list(valuation.get("warnings") or []),
    )


def generate_purchase_offers(
    session: Session, save_id: int, instance_id: int, budget: float | None = None
) -> ToolCall:
    """``generate_purchase_offers`` — 三套买入方案（确定性）。"""
    director = _director()
    instance = _instance_in_save(session, save_id, instance_id)
    result = director.generate_purchase_offers(session, instance, budget=budget)
    types = "、".join(offer["offer_type"] for offer in result["offers"]) or "无"
    return ToolCall(
        name="generate_purchase_offers",
        arguments={"instance_id": instance_id, "budget": budget},
        result=result,
        summary=f"生成 {len(result['offers'])} 套买入方案（{types}）",
        warnings=list(result.get("warnings") or []),
    )


def generate_sale_offers(session: Session, save_id: int, instance_id: int) -> ToolCall:
    """``generate_sale_offers`` — 三套出售方案与阵容/工资影响。"""
    director = _director()
    instance = _instance_in_save(session, save_id, instance_id)
    result = director.generate_sale_offers(session, instance)
    return ToolCall(
        name="generate_sale_offers",
        arguments={"instance_id": instance_id},
        result=result,
        summary=f"生成 {len(result['offers'])} 套出售方案",
        warnings=list(result.get("warnings") or []),
    )


def generate_loan_offers(session: Session, save_id: int, instance_id: int) -> ToolCall:
    """``generate_loan_offers`` — 三套租借方案（低成本/发展型/租借后买断）。"""
    director = _director()
    instance = _instance_in_save(session, save_id, instance_id)
    result = director.generate_loan_offers(session, instance)
    return ToolCall(
        name="generate_loan_offers",
        arguments={"instance_id": instance_id},
        result=result,
        summary=f"生成 {len(result['offers'])} 套租借方案",
        warnings=list(result.get("warnings") or []),
    )


def get_transfer_opportunities(
    session: Session,
    save_id: int,
    opportunity_type: str | None = None,
    group: str | None = None,
    limit: int = 20,
) -> ToolCall:
    """``get_transfer_opportunities`` — 全局机会雷达（真实状态与 AI 推测定性分离）。"""
    from ..services import transfer_radar

    summary = transfer_radar.summary(session, save_id)
    listing = transfer_radar.list_opportunities(
        session, save_id, opportunity_type=opportunity_type, group=group, limit=limit, auto_scan=False
    )
    warnings = ["当前数据源不提供离队意愿字段，雷达不会把推测包装成“想离队”"]
    if summary["capabilities"]["known_club_players"] < summary["capabilities"]["total_players"]:
        warnings.append("多数球员没有俱乐部归属，俱乐部筛选只覆盖已知俱乐部")
    return ToolCall(
        name="get_transfer_opportunities",
        arguments={"type": opportunity_type, "group": group, "limit": limit},
        result={
            "counts": summary["counts"],
            "capabilities": summary["capabilities"],
            "items": listing["items"],
            "total": listing["total"],
        },
        summary=f"当前存档共 {listing['total']} 个机会（挂牌 {summary['counts']['listed']}，可租借 {summary['counts']['loan_listed']}）",
        warnings=warnings,
    )


def get_transfer_strategy_cases(
    session: Session, save_id: int, instance_id: int | None = None, limit: int = 10
) -> ToolCall:
    """``get_transfer_strategy_cases`` — 历史成交案例、相似案例与规则归纳。"""
    from ..services import transfer_strategy

    if instance_id is not None:
        _instance_in_save(session, save_id, instance_id)
        result = transfer_strategy.similar_cases(session, save_id, instance_id, limit=limit)
        summary = f"匹配到 {result['total']} 个相似成交案例"
        warnings = [] if result["available"] else [result["message"]]
        arguments = {"instance_id": instance_id, "limit": limit}
    else:
        cases = transfer_strategy.list_cases(session, save_id, limit=limit)
        insights = transfer_strategy.insights(session, save_id)
        result = {"cases": cases, "insights": insights}
        summary = f"案例库 {cases['total']} 条，可归纳策略 {sum(1 for p in insights['patterns'] if p['sufficient_sample'])} 条"
        warnings = [] if cases["available"] else [cases["message"]]
        arguments = {"limit": limit}
    return ToolCall(
        name="get_transfer_strategy_cases",
        arguments=arguments,
        result=result,
        summary=summary,
        warnings=[w for w in warnings if w],
    )


def record_negotiation_event(
    session: Session,
    save_id: int,
    negotiation_id: int,
    event_type: str,
    amount: float | None = None,
    data: dict[str, object] | None = None,
) -> ToolCall:
    """``record_negotiation_event`` — 只记录用户真实谈判，不提交游戏内报价。"""
    from ..models import TransferNegotiation

    director = _director()
    negotiation = session.get(TransferNegotiation, negotiation_id)
    if negotiation is None or negotiation.fm_save_id != save_id:
        raise ValueError("谈判记录不存在或不属于当前存档")
    try:
        event, duplicate = director.append_event(
            session, negotiation, event_type=event_type, amount=amount, data=dict(data or {})
        )
    except ValueError as exc:
        raise ValueError(str(exc)) from exc
    return ToolCall(
        name="record_negotiation_event",
        arguments={"negotiation_id": negotiation_id, "event_type": event_type, "amount": amount},
        result={
            "event_id": event.id,
            "duplicate": duplicate,
            "negotiation_status": negotiation.status,
        },
        summary=f"已记录 {event_type}，当前状态 {negotiation.status}",
        warnings=[],
    )


def review_negotiation(session: Session, save_id: int, negotiation_id: int) -> ToolCall:
    """``review_negotiation`` — 复盘已完成谈判。"""
    from ..models import TransferNegotiation

    director = _director()
    negotiation = session.get(TransferNegotiation, negotiation_id)
    if negotiation is None or negotiation.fm_save_id != save_id:
        raise ValueError("谈判记录不存在或不属于当前存档")
    review = director.review_negotiation(session, negotiation)
    return ToolCall(
        name="review_negotiation",
        arguments={"negotiation_id": negotiation_id},
        result=review,
        summary=f"{review['outcome']}，{review['round_count']} 轮",
        warnings=list(review.get("warnings") or []),
    )


# ---------------------------------------------------------------------------
# V4.4.0–V4.4.4：全球市场学习与预算引援工具
#
# 所有工具返回都带 source / confidence / sample_size / unknown 字段，LLM 只负责解释，
# 价格计算、预算检查与数据验证由确定性服务完成。
# ---------------------------------------------------------------------------


def get_global_transfer_market(session: Session, save_id: int, criteria: dict | None = None) -> ToolCall:
    """``get_global_transfer_market`` — 全球市场统计、覆盖与样本量。"""
    from ..services import market_initialization, market_knowledge

    data = criteria or {}
    status = market_initialization.market_learning_status(session, save_id)
    baseline = market_knowledge.market_baseline(session, save_id, data)
    result = {"status": status, "baseline": baseline}
    return ToolCall(
        "get_global_transfer_market",
        {"save_id": save_id, "criteria": data},
        result,
        f"覆盖 {status['coverage']['global_status']}，样本 {baseline['sample_size']}，置信度 {baseline['confidence']}",
        warnings=list(baseline.get("warnings") or []),
    )


def get_transfer_window_history(
    session: Session, save_id: int, season: str | None = None, window_type: str | None = None, limit: int = 100
) -> ToolCall:
    """``get_transfer_window_history`` — 指定赛季/窗口的交易记录摘要。"""
    from ..models import Transfer
    from ..services import transfer_windows
    from sqlalchemy import select

    summary = transfer_windows.coverage_summary(session, save_id)
    targets = [
        window for window in summary["windows"]
        if (season is None or window["season_id"] == season)
        and (window_type is None or window["window_type"] == window_type)
    ]
    rows = session.scalars(
        select(Transfer).where(Transfer.fm_save_id == save_id).limit(max(1, min(limit, 500)))
    ).all()
    items = [
        {
            "player_name": row.player_name,
            "from_club": row.from_club_name,
            "to_club": row.to_club_name,
            "status": row.status,
            "transfer_type": row.transfer_type,
            "date": row.transfer_date.isoformat() if row.transfer_date else None,
            "fee": row.effective_fee if row.effective_fee is not None else row.base_fee,
            "currency": row.currency,
            "source": row.source,
        }
        for row in rows
    ]
    return ToolCall(
        "get_transfer_window_history",
        {"save_id": save_id, "season": season, "window_type": window_type},
        {"windows": targets, "transfers": items, "sample_size": len(items)},
        f"匹配窗口 {len(targets)} 个，交易 {len(items)} 条",
        warnings=["历史交易只来自已导入/已读取的真实来源；Deal Table 仍为 BLOCKED。"] if not items else [],
    )


def get_transfer_clause_history(
    session: Session, save_id: int, clause_type: str | None = None, limit: int = 100
) -> ToolCall:
    """``get_transfer_clause_history`` — 历史交易条款。"""
    from ..services import transfer_clauses

    items = transfer_clauses.clause_history(session, save_id, clause_type=clause_type, limit=limit)
    return ToolCall(
        "get_transfer_clause_history",
        {"save_id": save_id, "clause_type": clause_type},
        {"items": items, "sample_size": len(items)},
        f"条款记录 {len(items)} 条",
        warnings=["未记录不等于不存在该条款。"] if not items else [],
    )


def get_player_transfer_affordability(
    session: Session, save_id: int, instance_id: int, fee: float | None = None, currency: str = "EUR",
    upfront_fee: float | None = None,
) -> ToolCall:
    """``get_player_transfer_affordability`` — 球员交易的可负担性。"""
    from ..services import budget_affordability

    result = budget_affordability.assess_affordability(
        session, save_id, fixed_fee=fee, currency=currency, upfront_fee=upfront_fee
    )
    return ToolCall(
        "get_player_transfer_affordability",
        {"save_id": save_id, "instance_id": instance_id, "fee": fee, "currency": currency},
        result,
        f"可负担性 {result['status']}，预算压力 {result['pressure']}",
        warnings=list(result.get("warnings") or []),
    )


def get_budget_aware_recommendations(
    session: Session, save_id: int, budget: float | None = None, currency: str = "EUR",
    slot: str | None = None, position_group: str | None = None, max_age: int | None = None, limit: int = 10,
) -> ToolCall:
    """``get_budget_aware_recommendations`` — 有限预算引援推荐。"""
    from ..services import recruitment_advisor

    result = recruitment_advisor.recommend(
        session, save_id, slot=slot, position_group=position_group, max_age=max_age,
        budget=budget, currency=currency, limit=limit,
    )
    return ToolCall(
        "get_budget_aware_recommendations",
        {"save_id": save_id, "budget": budget, "currency": currency, "slot": slot},
        result,
        f"预算状态 {result['budget_status']}，推荐 {len(result['items'])} 名球员",
        warnings=list(result.get("warnings") or []),
    )


def compare_transfer_structures(
    session: Session, save_id: int, instance_id: int, budget: float | None = None, currency: str = "EUR"
) -> ToolCall:
    """``compare_transfer_structures`` — 比较永久/分期/奖金/租借买断方案。"""
    from ..services import proposal_optimizer

    result = proposal_optimizer.generate_proposals(
        session, save_id, instance_id, budget=budget, currency=currency, persist=False
    )
    return ToolCall(
        "compare_transfer_structures",
        {"save_id": save_id, "instance_id": instance_id, "budget": budget},
        result,
        f"生成 {len(result['proposals'])} 种交易结构",
        warnings=["方案难度为定性判断，不提供真实接受概率。"] if result["proposals"] else ["缺少价格证据，无法生成方案。"],
    )


def get_transfer_learning_evidence(session: Session, save_id: int, instance_id: int) -> ToolCall:
    """``get_transfer_learning_evidence`` — 推荐/方案使用的真实历史证据。"""
    from ..models import PlayerInstance
    from ..services import club_profiles, market_knowledge
    from ..ingestion.attributes import position_group

    instance = session.get(PlayerInstance, instance_id)
    if instance is None or instance.fm_save_id != save_id:
        return ToolCall(
            "get_transfer_learning_evidence", {"save_id": save_id, "instance_id": instance_id},
            {}, "找不到该球员实例", warnings=["instance_not_found"],
        )
    baseline = market_knowledge.market_baseline(session, save_id, {"position_group": position_group(instance.position)})
    profile = club_profiles.get_profile(session, save_id, instance.club_id) if instance.club_id else {}
    result = {"market_baseline": baseline, "club_profile": profile}
    return ToolCall(
        "get_transfer_learning_evidence",
        {"save_id": save_id, "instance_id": instance_id},
        result,
        f"市场样本 {baseline['sample_size']}；俱乐部画像样本 {profile.get('sample_size', 0)}",
        warnings=list(baseline.get("warnings") or []),
    )


def get_learning_quality(session: Session, save_id: int) -> ToolCall:
    """``get_learning_quality`` — 学习样本量、覆盖与可信度。"""
    from ..services import learning_evaluation

    result = learning_evaluation.learning_quality(session, save_id)
    return ToolCall(
        "get_learning_quality",
        {"save_id": save_id},
        result,
        f"已完成交易 {result['transfers']['completed']} 笔，条款 {result['clauses']} 条，画像 {result['club_profiles']} 家",
        warnings=[] if result["sample_sufficient"] else ["样本不足，学习结论只能作为参考。"],
    )
