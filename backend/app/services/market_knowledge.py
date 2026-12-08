"""V4.3 Phase 3：跨赛季、跨存档的历史市场知识。

目标（任务书 §六）：

* 新赛季没有样本时，按「当前赛季 → 同存档历史 → 跨存档历史」回退，而不是直接说没有数据；
* 只统计**已完成且金额已披露**的交易；潜在、传闻、未完成、金额 NULL 一律不当作成交价；
* 输出中位数、P25/P75、样本量、金额覆盖率、时间范围、来源与置信度；
* 明确标注「长期市场知识，不是当前报价」，与当前俱乐部事实隔离。

本模块只读数据库，不写任何业务表；结果由工具层包装后进入 Agent 证据链。
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..analytics.deals import NON_STAT_TYPES
from ..ingestion.attributes import position_group as position_group_of
from ..models import Club, PlayerInstance, Transfer

MIN_SAMPLE = 8
HIGH_SAMPLE = 30

AGE_BANDS: dict[str, tuple[int, int]] = {
    "u21": (0, 20),
    "21-24": (21, 24),
    "25-28": (25, 28),
    "29+": (29, 200),
}

SOURCE_LABEL = {
    "current_season": "当前赛季",
    "same_save_history": "同存档历史赛季",
    "cross_save": "跨存档历史",
}


@dataclass(frozen=True)
class MarketScope:
    season: str | None = None
    position_group: str | None = None
    age_band: str | None = None
    league: str | None = None
    club_id: int | None = None
    save_ids: tuple[int, ...] | None = None
    # 存档边界：只统计该日期（含）之后实际发生的交易。
    min_date: date | None = None

    def describe(self) -> dict[str, Any]:
        return {
            "season": self.season,
            "position_group": self.position_group,
            "age_band": self.age_band,
            "league": self.league,
            "club_id": self.club_id,
            "scope": "current_save" if self.save_ids else "all_saves",
            "min_date": self.min_date.isoformat() if self.min_date else None,
        }


def season_key(season: str | None) -> int:
    if not season:
        return -1
    digits = "".join(character for character in str(season)[:4] if character.isdigit())
    return int(digits) if digits else -1


def _percentile(values: list[float], quantile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 2)
    position = (len(ordered) - 1) * quantile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return round(ordered[lower] * (1 - weight) + ordered[upper] * weight, 2)


def _describe_values(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"sample_size": 0, "median": None, "p25": None, "p75": None, "min": None, "max": None}
    return {
        "sample_size": len(values),
        "median": _percentile(values, 0.5),
        "p25": _percentile(values, 0.25),
        "p75": _percentile(values, 0.75),
        "min": round(min(values), 2),
        "max": round(max(values), 2),
    }


def _in_age_band(age: Any, band: str | None) -> bool:
    if band is None:
        return True
    limits = AGE_BANDS.get(band)
    if limits is None or age is None:
        # 未知年龄不被强行归入任何区间，避免把缺失当成年纪。
        return False
    return limits[0] <= int(age) <= limits[1]


def _latest_season(session: Session, save_id: int | None) -> str | None:
    stmt = select(Transfer.season).where(Transfer.season.is_not(None), Transfer.status == "completed")
    if save_id is not None:
        stmt = stmt.where(Transfer.fm_save_id == save_id)
    seasons = [season for season in session.scalars(stmt) if season]
    if not seasons:
        return None
    return max(seasons, key=season_key)


def collect_market(session: Session, scope: MarketScope) -> dict[str, Any]:
    """按范围聚合历史成交；返回统计、覆盖率、时间范围与来源。"""
    stmt = (
        select(
            Transfer.effective_fee,
            Transfer.currency,
            Transfer.season,
            Transfer.transfer_date,
            Transfer.player_age_at_transfer,
            Transfer.player_ca_at_transfer,
            Transfer.contract_remaining_months,
            PlayerInstance.position,
            Club.league,
        )
        .outerjoin(PlayerInstance, PlayerInstance.id == Transfer.player_instance_id)
        .outerjoin(Club, Club.id == Transfer.to_club_id)
        .where(
            Transfer.status == "completed",
            # 历史数据可能是大写（FREE/LOAN），必须大小写无关地排除非成交价格类型。
            func.lower(Transfer.transfer_type).not_in(NON_STAT_TYPES),
            # 合成演示数据（source=synthetic_fixture）只能用于测试，绝不能进入真实存档的市场知识。
            or_(Transfer.source.is_(None), Transfer.source.not_like("synthetic%")),
            # 快照对比得到的注册变更没有费用/类型，不属于成交样本，不能进入学习。
            or_(Transfer.source.is_(None), Transfer.source != "fm27_club_join"),
        )
    )
    if scope.save_ids:
        stmt = stmt.where(Transfer.fm_save_id.in_(scope.save_ids))
    if scope.season:
        stmt = stmt.where(Transfer.season == scope.season)
    if scope.club_id is not None:
        stmt = stmt.where(or_(Transfer.from_club_id == scope.club_id, Transfer.to_club_id == scope.club_id))
    if scope.min_date is not None:
        stmt = stmt.where(Transfer.transfer_date >= scope.min_date)
    rows = session.execute(stmt).all()

    total = 0
    priced: list[tuple[float, str]] = []
    seasons: dict[str, int] = {}
    dates: list[date] = []
    ages: list[int] = []
    cas: list[int] = []
    for fee, currency, season, transfer_date, age, ca, _contract, position, league in rows:
        if scope.position_group and position_group_of(position) != scope.position_group:
            continue
        if scope.league and str(league or "").strip().lower() != scope.league.strip().lower():
            continue
        if not _in_age_band(age, scope.age_band):
            continue
        total += 1
        if season:
            seasons[str(season)] = seasons.get(str(season), 0) + 1
        if isinstance(transfer_date, date):
            dates.append(transfer_date)
        if age is not None:
            ages.append(int(age))
        if ca is not None:
            cas.append(int(ca))
        if fee is not None:
            # V4.5.5：未知币种单独成组，不并入 EUR。
            priced.append((float(fee), str(currency or "UNKNOWN")))

    currencies: dict[str, list[float]] = {}
    for fee, currency in priced:
        currencies.setdefault(currency, []).append(fee)
    currency_stats = {currency: _describe_values(values) for currency, values in currencies.items()}
    single_currency = next(iter(currencies)) if len(currencies) == 1 else None
    values = currencies[single_currency] if single_currency else []
    summary = _describe_values(values) if single_currency else _describe_values([])

    coverage = round(len(priced) / total, 3) if total else 0.0
    warnings: list[str] = []
    if total and not priced:
        warnings.append("已完成交易都没有披露金额，无法计算价格统计")
    elif total and coverage < 0.8:
        warnings.append("部分已完成交易未披露金额，统计只覆盖已披露金额")
    if len(currencies) > 1:
        warnings.append("样本包含多种货币，未做汇率换算，不给出合并估值")
    if not seasons:
        warnings.append("没有可用的赛季信息")

    sample = summary["sample_size"]
    if sample >= HIGH_SAMPLE and coverage >= 0.8:
        confidence = "high"
    elif sample >= MIN_SAMPLE:
        confidence = "medium"
    elif sample > 0:
        confidence = "low"
    else:
        confidence = "none"

    return {
        "scope": scope.describe(),
        "total_completed": total,
        "sample_size": sample,
        "median": summary["median"],
        "p25": summary["p25"],
        "p75": summary["p75"],
        "min": summary["min"],
        "max": summary["max"],
        "currency": single_currency,
        "currency_stats": currency_stats,
        "fee_coverage": coverage,
        "seasons": sorted(seasons, key=season_key, reverse=True),
        "season_counts": dict(sorted(seasons.items(), key=lambda item: season_key(item[0]), reverse=True)),
        "time_range": {
            "from": min(dates).isoformat() if dates else None,
            "to": max(dates).isoformat() if dates else None,
        },
        "age_range": {"min": min(ages), "max": max(ages)} if ages else None,
        "ca_range": {"min": min(cas), "max": max(cas)} if cas else None,
        "confidence": confidence,
        "warnings": warnings,
        "source": "transfer_history",
        "long_term_knowledge": True,
        "is_quote": False,
    }


def market_baseline(session: Session, save_id: int, criteria: dict[str, Any] | None = None) -> dict[str, Any]:
    """市场基准：默认按 当前赛季 → 同存档历史 → 跨存档历史 回退。

    ``criteria["strict_season"]`` 为真时只使用当前赛季的真实成交，不回退到历史赛季
    （新开档的学习不需要上一个夏窗/冬窗的数据）。
    """
    data = criteria or {}
    position_group = str(data["position_group"]) if data.get("position_group") else None
    age_band = str(data["age_band"]) if data.get("age_band") else None
    league = str(data["league"]) if data.get("league") else None
    current_season = str(data["season"]) if data.get("season") else _latest_season(session, save_id)
    strict_season = bool(data.get("strict_season"))
    raw_min_date = data.get("min_date")
    if isinstance(raw_min_date, str) and raw_min_date:
        min_date = date.fromisoformat(raw_min_date[:10])
    elif isinstance(raw_min_date, date):
        min_date = raw_min_date
    else:
        min_date = None

    base = MarketScope(
        position_group=position_group,
        age_band=age_band,
        league=league,
        club_id=int(data["club_id"]) if data.get("club_id") else None,
        min_date=min_date,
    )
    scopes = [
        ("current_season", replace(base, season=current_season, save_ids=(save_id,))),
    ]
    if not strict_season:
        scopes.extend(
            [
                ("same_save_history", replace(base, season=None, save_ids=(save_id,))),
                ("cross_save", replace(base, season=None, save_ids=None)),
            ]
        )
    fallback_chain: list[dict[str, Any]] = []
    collected: list[tuple[str, dict[str, Any]]] = []
    for name, scope in scopes:
        stats = collect_market(session, scope)
        collected.append((name, stats))
        fallback_chain.append(
            {
                "source": name,
                "label": SOURCE_LABEL[name],
                "season": scope.season,
                "sample_size": stats["sample_size"],
                "total_completed": stats["total_completed"],
                "confidence": stats["confidence"],
            }
        )
        if stats["sample_size"] >= MIN_SAMPLE:
            break

    source, market = collected[-1]
    # 仍然不足时扩大范围：先放宽位置/年龄，再放宽联赛。
    widened: dict[str, Any] | None = None
    if not strict_season and market["sample_size"] < MIN_SAMPLE and (position_group or age_band or league):
        widened_scope = replace(base, season=None, position_group=None, age_band=None, save_ids=None)
        widened_stats = collect_market(session, widened_scope)
        widened = {"scope": widened_scope.describe(), "sample_size": widened_stats["sample_size"]}
        fallback_chain.append(
            {
                "source": "widened_scope",
                "label": "扩大位置/年龄范围",
                "season": None,
                "sample_size": widened_stats["sample_size"],
                "total_completed": widened_stats["total_completed"],
                "confidence": widened_stats["confidence"],
            }
        )
        if widened_stats["sample_size"] > market["sample_size"]:
            market = widened_stats

    warnings = list(market.get("warnings") or [])
    if source != "current_season":
        warnings.append(f"当前赛季样本不足，已回退到{SOURCE_LABEL[source]}")
    if market["sample_size"] < MIN_SAMPLE:
        warnings.append(f"市场样本不足（{market['sample_size']} < {MIN_SAMPLE}），只能作为参考，不能当作真实报价")
    if widened and widened["sample_size"] > (market.get("sample_size") or 0):
        warnings.append("已扩大位置/年龄范围以增加样本")

    confidence = market["confidence"]
    if source == "cross_save" and confidence == "high":
        # 跨存档知识可以支撑趋势，但不应与当前存档的高置信度结论等量齐观。
        confidence = "medium"

    return {
        **market,
        "baseline_source": source,
        "baseline_label": SOURCE_LABEL.get(source, source),
        "current_season": current_season,
        "season_label": current_season,
        "is_current_season": source == "current_season",
        "historical_reference": source != "current_season",
        "knowledge_scope": "current" if source == "current_season" else "historical",
        "sample_sufficient": market["sample_size"] >= MIN_SAMPLE,
        "fallback_chain": fallback_chain,
        "widened_scope": widened,
        "confidence": confidence,
        "warnings": list(dict.fromkeys(warnings)),
        "not_a_quote": True,
        "note": "长期市场知识，仅用于估值与谈判参考，不代表任何当前报价或成交承诺",
    }
