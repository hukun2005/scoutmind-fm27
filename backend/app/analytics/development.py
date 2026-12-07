"""Player Development: growth tracking, development advice and potential outlook.

The module never claims to predict a player's future CA. It reports three separate things:

* **Growth facts** — the CA/value/minutes change between observed snapshots, with the interval that produced it.
* **Growth rate** — ``(CA_t − CA_t−1) / Δmonths`` for each observed interval and for the whole window.
* **Outlook** — a probability band derived from the observed rate, the remaining PA−CA room and the player's age.
  The band is a heuristic projection with an explicit uncertainty window; it is labelled as an estimate, and the
  response states the inputs and the sample size behind it.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from ..ingestion.attributes import SLOT_NAMES_ZH, position_group, slot_of
from ..localization import resolve_player_name_zh
from ..models import (
    Club,
    Player,
    PlayerAttribute,
    PlayerAttributeValue,
    PlayerInstance,
    PlayerObservationCanonical,
    PlayerSnapshot,
)
from .canonical import select_canonical_snapshots, select_canonical_snapshots_bulk
from ..utils import iso
from .recruitment import POSITION_TEMPLATES
from .scoring import score_attributes

ALGORITHM_VERSION = "development-1"

#: A player is expected to grow until this age; the projection only extrapolates inside this window.
GROWTH_AGE_LIMIT = 24

#: Minimum months between two snapshots before a rate is reported.
MIN_INTERVAL_MONTHS = 1

#: Uncertainty applied to the projected ability, wider when the observed window is short.
PROJECTION_UNCERTAINTY = 0.25

OUTLOOK_BANDS = (
    ("on_track", "大概率达到潜力区间", 0.95),
    ("close", "可能接近潜力区间", 0.85),
    ("gap", "与潜力区间有差距", 0.7),
    ("stalled", "停滞风险高", 0.0),
)


def growth_profile(session: Session, instance_id: int, context: dict[str, object] | None = None) -> dict[str, object]:
    """Growth timeline, rate, advice and outlook for one player."""
    instance = session.get(PlayerInstance, instance_id)
    if instance is None:
        raise ValueError("player instance not found")
    player = session.get(Player, instance.player_id)
    snapshots, canonical_meta = select_canonical_snapshots(
        session, instance.fm_save_id, instance_id, legacy_if_missing=True
    )
    # 同一 game_date 只保留一个观测点，并按游戏日期排序；否则同一天的多条快照
    # 或乱序观察到的事件会产生负区间、0 月区间和不可计算的成长率。
    snapshots = _dedupe_by_date(snapshots)
    positions = _positions(session, instance_id)
    points = _timeline(session, snapshots)
    rates = _rates(points)
    if not snapshots:
        reason = (
            "canonicalization_pending：该球员没有可用的 canonical 观测，冲突组不得进入成长分析"
            if canonical_meta["excluded_conflict_count"] or canonical_meta["pending_canonical_count"]
            else "该球员还没有任何快照，无法分析成长"
        )
        return {
            "player": _player_payload(instance, player, None),
            "points": [],
            "rates": {"intervals": [], "overall_per_month": None, "recent_per_month": None, "classification": "unknown"},
            "advice": [
                {
                    "action": "等待数据",
                    "reason": reason,
                    "confidence": "none",
                    "evidence": [reason],
                }
            ],
            "outlook": {"band": "unknown", "label": "数据不足", "rationale": reason, "probability": None},
            "data_gaps": [reason],
            "attribute_trends": _attribute_trends(session, snapshots),
            "canonicalization": canonical_meta,
            "algorithm_version": ALGORITHM_VERSION,
        }
    latest = snapshots[-1]
    advice = _advice(points, rates, latest, context or {})
    outlook = _outlook(points, rates, latest)
    player_payload = _player_payload(instance, player, positions)
    player_payload.update(
        {
            "age": latest.age,
            "ca": latest.ca,
            "pa": latest.pa,
            "market_value": latest.market_value,
            "club_id": latest.club_id,
        }
    )
    gaps: list[str] = []
    if all(snapshot.minutes_played is None for snapshot in snapshots):
        gaps.append("出场时间缺失，无法判断比赛负荷对成长的影响")
    if all(snapshot.pa is None for snapshot in snapshots):
        gaps.append("PA 缺失，潜力区间无法对比")
    if len(snapshots) < 2:
        gaps.append("只有 1 个快照，无法计算成长速率")
    return {
        "player": player_payload,
        "points": points,
        "rates": rates,
        "advice": advice,
        "outlook": outlook,
        "data_gaps": gaps,
        "attribute_trends": _attribute_trends(session, snapshots),
        "canonicalization": canonical_meta,
        "algorithm_version": ALGORITHM_VERSION,
    }


def development_board(
    session: Session, save_id: int, limit: int = 50, min_age: int | None = 23
) -> dict[str, object]:
    """All tracked players with at least two snapshots, ordered by growth rate.

    V4.2.1 splits the work into three stages so a save with tens of thousands of players no
    longer hydrates every snapshot ORM row:

    1. eligible players are selected in SQL (≥ 2 usable canonical points, or ≥ 2 raw snapshots
       for players that have no canonical rows yet);
    2. only ``(game_date, ca)`` columns are read to reproduce ``_rates`` and rank the page;
    3. the full payload (timeline, outlook, advice) is materialised for the requested page only.

    Canonical selection, growth math and the response shape are unchanged; the result is cached
    per save and invalidated by ``query_cache.data_revision``.
    """
    from ..services import query_cache

    return query_cache.cached(
        session,
        save_id,
        "development_board",
        {"limit": limit, "min_age": min_age},
        lambda: _development_board_uncached(session, save_id, limit, min_age),
    )


#: Canonical statuses whose snapshot is usable as an observation point (same set as canonical.py).
_CANONICAL_ALLOWED = {"resolved", "resolved_auto", "resolved_manual"}

_BOARD_NOTE = "只统计至少有两个快照的球员；没有速率就没有成长结论"


def _snapshot_date_expr():
    """SQL expression mirroring ``timestamp.game_date or timestamp.observed_at.date()``."""
    return func.coalesce(PlayerSnapshot.game_date, func.date(PlayerSnapshot.observed_at))


def _date_text(value: object) -> str:
    """Normalise a SQL date/date-like value into the ISO ``YYYY-MM-DD`` text used by ``_rates``."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)[:10]


def _overall_rate(points: list[tuple[str, object]]) -> float | None:
    """Reproduce ``_rates``' overall per-month rate from ``(date, ca)`` pairs only."""
    valid: list[float] = []
    for (start, before), (end, after) in zip(points, points[1:]):
        months = _months_between(start, end)
        delta = _delta(before, after)
        if months is not None and months >= MIN_INTERVAL_MONTHS and delta is not None:
            valid.append(round(float(delta) / months, 4))
    return round(sum(valid) / len(valid), 4) if valid else None


def _canonical_point_counts(session: Session, save_id: int) -> dict[int, int]:
    """Players with at least two canonical points that link to a same-date snapshot."""
    snapshot_date = _snapshot_date_expr()
    rows = session.execute(
        select(PlayerObservationCanonical.player_instance_id, func.count())
        .join(PlayerInstance, PlayerInstance.id == PlayerObservationCanonical.player_instance_id)
        .join(PlayerSnapshot, PlayerSnapshot.id == PlayerObservationCanonical.canonical_snapshot_id)
        .where(
            PlayerObservationCanonical.fm_save_id == save_id,
            PlayerInstance.fm_save_id == save_id,
            PlayerObservationCanonical.status.in_(_CANONICAL_ALLOWED),
            snapshot_date == PlayerObservationCanonical.game_date,
        )
        .group_by(PlayerObservationCanonical.player_instance_id)
        .having(func.count() >= 2)
    )
    return {int(instance_id): int(count) for instance_id, count in rows}


def _has_canonical_rows(session: Session, save_id: int) -> bool:
    return (
        session.scalar(
            select(PlayerObservationCanonical.id)
            .where(PlayerObservationCanonical.fm_save_id == save_id)
            .limit(1)
        )
        is not None
    )


def _legacy_snapshot_counts(session: Session, save_id: int, has_canonical: bool) -> dict[int, int]:
    """Players with at least two distinct game dates and no canonical rows (legacy fallback).

    Same-day rescans are one observation, so the count is over distinct dates rather than rows;
    otherwise two scans on the same game day would look like a growth timeline.
    """
    snapshot_date = _snapshot_date_expr()
    stmt = (
        select(PlayerSnapshot.player_instance_id, func.count(func.distinct(snapshot_date)))
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(PlayerInstance.fm_save_id == save_id)
    )
    if has_canonical:
        stmt = stmt.where(
            ~exists(
                select(PlayerObservationCanonical.id).where(
                    PlayerObservationCanonical.fm_save_id == save_id,
                    PlayerObservationCanonical.player_instance_id == PlayerSnapshot.player_instance_id,
                )
            )
        )
    stmt = stmt.group_by(PlayerSnapshot.player_instance_id).having(
        func.count(func.distinct(snapshot_date)) >= 2
    )
    return {int(instance_id): int(count) for instance_id, count in session.execute(stmt)}


def _latest_raw_ages(session: Session, save_id: int, eligible: set[int]) -> dict[int, int | None]:
    """Latest raw snapshot age per player; the board's age filter uses raw data, as before."""
    latest = (
        select(
            PlayerSnapshot.player_instance_id.label("instance_id"),
            func.max(PlayerSnapshot.observed_at).label("latest"),
        )
        .group_by(PlayerSnapshot.player_instance_id)
        .subquery()
    )
    stmt = (
        select(PlayerSnapshot.player_instance_id, PlayerSnapshot.age)
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .join(
            latest,
            (latest.c.instance_id == PlayerSnapshot.player_instance_id)
            & (latest.c.latest == PlayerSnapshot.observed_at),
        )
        .where(PlayerInstance.fm_save_id == save_id)
    )
    if len(eligible) <= 900:
        stmt = stmt.where(PlayerSnapshot.player_instance_id.in_(eligible))
    return {int(instance_id): age for instance_id, age in session.execute(stmt)}


def _board_overall_rates(
    session: Session,
    save_id: int,
    candidates: list[int],
    canonical_ids: set[int],
    legacy_ids: set[int],
) -> dict[int, float | None]:
    """Rank-only growth rates; never loads ORM snapshots or computes advice/outlook."""
    series: dict[int, list[tuple[str, object]]] = {}
    candidate_set = set(candidates)

    if canonical_ids:
        snapshot_date = _snapshot_date_expr()
        rows = session.execute(
            select(
                PlayerObservationCanonical.player_instance_id,
                snapshot_date,
                PlayerSnapshot.ca,
            )
            .join(PlayerInstance, PlayerInstance.id == PlayerObservationCanonical.player_instance_id)
            .join(PlayerSnapshot, PlayerSnapshot.id == PlayerObservationCanonical.canonical_snapshot_id)
            .where(
                PlayerObservationCanonical.fm_save_id == save_id,
                PlayerInstance.fm_save_id == save_id,
                PlayerObservationCanonical.status.in_(_CANONICAL_ALLOWED),
                snapshot_date == PlayerObservationCanonical.game_date,
            )
            .order_by(PlayerObservationCanonical.player_instance_id, PlayerObservationCanonical.id)
        )
        for instance_id, observed, ca in rows:
            iid = int(instance_id)
            if iid not in candidate_set:
                continue
            series.setdefault(iid, []).append((_date_text(observed), ca))

    if legacy_ids:
        snapshot_date = _snapshot_date_expr()
        rows = session.execute(
            select(PlayerSnapshot.player_instance_id, snapshot_date, PlayerSnapshot.ca)
            .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
            .where(PlayerInstance.fm_save_id == save_id)
            .order_by(PlayerSnapshot.player_instance_id, PlayerSnapshot.observed_at, PlayerSnapshot.id)
        )
        # 同一游戏日只保留最后一次观测：重复扫描是同一观测点，不是成长点。
        legacy_series: dict[int, dict[str, object]] = {}
        for instance_id, observed, ca in rows:
            iid = int(instance_id)
            if iid not in legacy_ids:
                continue
            legacy_series.setdefault(iid, {})[_date_text(observed)] = ca
        for iid, points in legacy_series.items():
            series[iid] = sorted(points.items())

    return {iid: _overall_rate(series.get(iid, [])) for iid in candidates}


def _development_board_uncached(
    session: Session, save_id: int, limit: int, min_age: int | None
) -> dict[str, object]:
    from .squad import user_club

    has_canonical = _has_canonical_rows(session, save_id)
    canonical_counts = _canonical_point_counts(session, save_id)
    legacy_counts = _legacy_snapshot_counts(session, save_id, has_canonical)
    eligible = set(canonical_counts) | set(legacy_counts)

    if not eligible:
        return _empty_board(session, save_id, min_age)

    if min_age is not None:
        latest_age = _latest_raw_ages(session, save_id, eligible)
        candidates = sorted(
            iid
            for iid in eligible
            if iid in latest_age and latest_age[iid] is not None and latest_age[iid] <= min_age
        )
    else:
        candidates = sorted(eligible)

    if not candidates:
        return _empty_board(session, save_id, min_age)

    canonical_ids = {iid for iid in candidates if iid in canonical_counts}
    legacy_ids = {iid for iid in candidates if iid in legacy_counts and iid not in canonical_counts}
    overall = _board_overall_rates(session, save_id, candidates, canonical_ids, legacy_ids)
    ranked = sorted(candidates, key=lambda iid: -(overall.get(iid) or 0.0))
    page_ids = ranked[:limit]

    club = user_club(session, save_id)
    context = _squad_context(session, club.id if club else None, save_id)
    canonical = select_canonical_snapshots_bulk(session, save_id, page_ids)
    instances = {
        instance.id: instance
        for instance in session.scalars(select(PlayerInstance).where(PlayerInstance.id.in_(page_ids)))
    }
    player_ids = {instance.player_id for instance in instances.values()}
    players = (
        {player.id: player for player in session.scalars(select(Player).where(Player.id.in_(player_ids)))}
        if player_ids
        else {}
    )

    rows: list[dict[str, object]] = []
    for instance_id in page_ids:
        instance = instances.get(instance_id)
        if instance is None:
            continue
        snapshots, _meta = canonical.get(instance_id, ([], {}))
        snapshots = _dedupe_by_date(snapshots)
        if len(snapshots) < 2:
            continue
        points = _timeline(session, snapshots)
        rates = _rates(points)
        latest = snapshots[-1]
        player_payload = _player_payload(instance, players.get(instance.player_id), None)
        player_payload.update(
            {
                "age": latest.age,
                "ca": latest.ca,
                "pa": latest.pa,
                "market_value": latest.market_value,
                "club_id": latest.club_id,
            }
        )
        rows.append(
            {
                "player": player_payload,
                "overall_per_month": rates["overall_per_month"],
                "recent_per_month": rates["recent_per_month"],
                "classification": rates["classification"],
                "ca_delta": _delta(points[0]["ca"], points[-1]["ca"]),  # type: ignore[index]
                "outlook": _outlook(points, rates, latest),
                "advice_top": (_advice(points, rates, latest, context) or [{}])[0],
            }
        )

    rows.sort(key=lambda row: -(float(row["overall_per_month"] or 0)))
    return {
        "items": rows[:limit],
        "total": len(candidates),
        "min_age": min_age,
        "algorithm_version": ALGORITHM_VERSION,
        "note": _BOARD_NOTE,
    }


def _empty_board(session: Session, save_id: int, min_age: int | None) -> dict[str, object]:
    """空榜单必须说明原因：区分“没有快照”“只有一个游戏日期”“canonical 冲突”等。"""
    from .history_pipeline import diagnose_empty

    diagnosis = diagnose_empty(session, save_id)
    return {
        "items": [],
        "total": 0,
        "min_age": min_age,
        "algorithm_version": ALGORITHM_VERSION,
        "note": _BOARD_NOTE,
        "empty_reason": {"code": diagnosis["code"], "message": diagnosis["message"]},
        "pipeline": diagnosis["layers"],
    }


def _dedupe_by_date(snapshots: list[PlayerSnapshot]) -> list[PlayerSnapshot]:
    """同一游戏日只保留最后一次观测：同日重复扫描是同一观测点，不构成成长区间。"""
    last: dict[str, PlayerSnapshot] = {}
    for snapshot in snapshots:
        last[_date_text(snapshot.game_date or snapshot.observed_at.date())] = snapshot
    return [last[key] for key in sorted(last)]


def _timeline(session: Session, snapshots: list[PlayerSnapshot]) -> list[dict[str, object]]:
    points: list[dict[str, object]] = []
    for index, snapshot in enumerate(snapshots):
        previous = snapshots[index - 1] if index else None
        points.append(
            {
                "snapshot_id": snapshot.id,
                "date": (snapshot.game_date or snapshot.observed_at.date()).isoformat(),
                "observed_at": iso(snapshot.observed_at),
                "age": snapshot.age,
                "ca": snapshot.ca,
                "pa": snapshot.pa,
                "market_value": snapshot.market_value,
                "wage": snapshot.wage,
                "minutes_played": snapshot.minutes_played,
                "appearances": snapshot.appearances,
                "goal_contributions": _goal_contributions(snapshot),
                "ca_delta": _delta(previous.ca, snapshot.ca) if previous else None,
                "value_delta": _delta(previous.market_value, snapshot.market_value) if previous else None,
                "minutes_delta": _delta(previous.minutes_played, snapshot.minutes_played) if previous else None,
                "change_label": _change_label(previous, snapshot) if previous else "初始记录",
            }
        )
    return points


def _rates(points: list[dict[str, object]]) -> dict[str, object]:
    intervals: list[dict[str, object]] = []
    for previous, current in zip(points, points[1:]):
        months = _months_between(str(previous["date"]), str(current["date"]))
        delta = current["ca_delta"]
        intervals.append(
            {
                "from": previous["date"],
                "to": current["date"],
                "months": months,
                "ca_delta": delta,
                "per_month": round(float(delta) / months, 4)
                if months is not None and months >= MIN_INTERVAL_MONTHS and delta is not None
                else None,
            }
        )
    valid = [interval for interval in intervals if interval["per_month"] is not None]
    overall = round(sum(float(item["per_month"]) for item in valid) / len(valid), 4) if valid else None
    recent = float(valid[-1]["per_month"]) if valid else None
    return {
        "intervals": intervals,
        "overall_per_month": overall,
        "recent_per_month": recent,
        "classification": _classify(overall),
        "formula": "GrowthRate = (CA_t − CA_t−1) / Δ月",
        "sample_size": len(valid),
    }


def _advice(
    points: list[dict[str, object]],
    rates: dict[str, object],
    latest: PlayerSnapshot,
    context: dict[str, object],
) -> list[dict[str, object]]:
    advice: list[dict[str, object]] = []
    age = latest.age
    ca = latest.ca
    pa = latest.pa
    minutes = latest.minutes_played
    overall = rates.get("overall_per_month")
    squad_median = context.get("squad_median_ca")
    slot_best = context.get("slot_best_ca")

    if age is not None and age <= 21 and minutes is not None and minutes < 900:
        advice.append(
            {
                "action": "考虑外租获取出场时间",
                "reason": "年轻且出场时间不足，缺乏比赛锻炼会拖慢成长",
                "confidence": "medium",
                "evidence": [f"{age} 岁，本赛季出场 {minutes} 分钟"],
            }
        )
    if minutes is not None and minutes >= 1500 and ca is not None and slot_best and float(ca) >= float(slot_best) - 10:
        advice.append(
            {
                "action": "保留在一线队",
                "reason": "出场时间充足且能力已接近该位置主力",
                "confidence": "high",
                "evidence": [f"出场 {minutes} 分钟", f"CA {ca}，同位置最高 {slot_best}"],
            }
        )
    if overall is not None and float(overall) > 0 and minutes is not None and minutes < 1200:
        advice.append(
            {
                "action": "增加比赛时间",
                "reason": "能力在增长但比赛负荷偏低，增加出场有助于兑现潜力",
                "confidence": "medium",
                "evidence": [f"月均成长 {overall}", f"出场 {minutes} 分钟"],
            }
        )
    if _stagnant(points) and age is not None and age <= 23:
        advice.append(
            {
                "action": "排查发展停滞",
                "reason": "多个快照之间能力没有变化",
                "confidence": "medium",
                "evidence": [f"最近 {len(points)} 个快照 CA 未变化"],
            }
        )
    if age is not None and age >= 29 and overall is not None and float(overall) < 0:
        advice.append(
            {
                "action": "评估出售或降低使用强度",
                "reason": "年龄进入下降区间且能力已开始下滑",
                "confidence": "high",
                "evidence": [f"{age} 岁", f"月均成长 {overall}"],
            }
        )
    if age is not None and age >= 30 and pa is not None and ca is not None and pa - ca <= 2:
        advice.append(
            {
                "action": "规划接班",
                "reason": "潜力空间已用尽，需要提前寻找替代者",
                "confidence": "high",
                "evidence": [f"PA−CA 仅 {pa - ca}"],
            }
        )
    position_hint = context.get("position_hint")
    if isinstance(position_hint, dict) and position_hint.get("better_position"):
        advice.append(
            {
                "action": f"尝试改打 {position_hint['better_position']}",
                "reason": "按当前属性组合，另一个位置的模板评分明显更高",
                "confidence": "low",
                "evidence": [str(position_hint.get("evidence") or "")],
            }
        )
    if not advice:
        advice.append(
            {
                "action": "保持现状",
                "reason": "现有数据没有触发任何调整信号",
                "confidence": "low",
                "evidence": ["成长速率、出场时间与年龄均处于常规区间"],
            }
        )
    return advice


def _outlook(points: list[dict[str, object]], rates: dict[str, object], latest: PlayerSnapshot) -> dict[str, object]:
    """Projected ability band with an explicit uncertainty window, never a single predicted CA."""
    ca = latest.ca
    pa = latest.pa
    age = latest.age
    overall = rates.get("overall_per_month")
    if ca is None or pa is None or age is None or overall is None:
        return {
            "band": "unknown",
            "label": "数据不足",
            "probability": None,
            "projected_low": None,
            "projected_high": None,
            "rationale": "需要 CA、PA、年龄与至少两个快照才能给出区间",
            "inputs": {"ca": ca, "pa": pa, "age": age, "rate_per_month": overall},
        }
    months = max(0, (GROWTH_AGE_LIMIT - age) * 12)
    rate = float(overall)
    decay = 0.6
    projected = float(ca) + rate * months * decay
    low = round(projected * (1 - PROJECTION_UNCERTAINTY), 1)
    high = round(min(float(pa), projected * (1 + PROJECTION_UNCERTAINTY)), 1)
    ratio = projected / float(pa) if pa else 0.0
    band, label, _ = next(
        ((key, band_label, threshold) for key, band_label, threshold in OUTLOOK_BANDS if ratio >= threshold),
        ("stalled", "停滞风险高", 0.0),
    )
    probability = round(max(0.0, min(1.0, ratio)), 2)
    return {
        "band": band,
        "label": label,
        "probability": probability,
        "projected_low": low,
        "projected_high": high,
        "projected_center": round(projected, 1),
        "horizon_age": GROWTH_AGE_LIMIT,
        "rationale": (
            f"按最近 {months} 个月观测、月均 {rate:+.2f} CA、{age} 岁到 {GROWTH_AGE_LIMIT} 岁线性外推并施加"
            f" {decay:.0%} 衰减；区间为外推值的 ±{PROJECTION_UNCERTAINTY:.0%}。这是等级与区间，不是精确 CA 预测"
        ),
        "inputs": {
            "ca": ca,
            "pa": pa,
            "age": age,
            "rate_per_month": rate,
            "snapshots": len(points),
        },
        "missing": [],
    }


def _squad_context(session: Session, club_id: int | None, save_id: int) -> dict[str, object]:
    """Median CA and best CA per slot of the managed club, used by the advice rules."""
    if club_id is None:
        return {}
    from .players import latest_snapshot_subquery

    base = latest_snapshot_subquery()
    rows = session.execute(select(base).where(base.c.fm_save_id == save_id, base.c.club_id == club_id)).all()
    values = [float(row.ca) for row in rows if row.ca is not None]
    if not values:
        return {}
    ordered = sorted(values)
    median = ordered[len(ordered) // 2] if len(ordered) % 2 else (ordered[len(ordered) // 2 - 1] + ordered[len(ordered) // 2]) / 2
    best_by_slot: dict[str, float] = {}
    for row in rows:
        if row.ca is None:
            continue
        slot = slot_of(row.position)
        if slot and float(row.ca) > best_by_slot.get(slot, 0.0):
            best_by_slot[slot] = float(row.ca)
    return {"squad_median_ca": median, "slot_best_by_slot": best_by_slot, "club_id": club_id}


def _positions(session: Session, instance_id: int) -> dict[str, object]:
    """Best-scoring position template for a player, used as a position-change hint."""
    snapshot = session.scalar(
        select(PlayerSnapshot)
        .where(PlayerSnapshot.player_instance_id == instance_id)
        .order_by(PlayerSnapshot.observed_at.desc())
        .limit(1)
    )
    if snapshot is None:
        return {}
    readings = {
        key: float(value)
        for key, value in session.execute(
            select(PlayerAttribute.key, PlayerAttributeValue.value)
            .join(PlayerAttribute, PlayerAttribute.id == PlayerAttributeValue.attribute_id)
            .where(PlayerAttributeValue.player_snapshot_id == snapshot.id)
        ).all()
    }
    if not readings:
        return {}
    names = {row.key: row.name_zh for row in session.scalars(select(PlayerAttribute))}
    current = (snapshot.position or "").upper()
    best_key = None
    best_score = None
    for key in ("GK", "DC", "DL", "DM", "MC", "AMC", "AML", "ST"):
        template = POSITION_TEMPLATES.get(key)
        if not template:
            continue
        result = score_attributes(readings, template, names)
        if float(result["coverage"]) < 0.5:
            continue
        if best_score is None or float(result["score"]) > best_score:
            best_key = key
            best_score = float(result["score"])
    current_template = POSITION_TEMPLATES.get(current)
    current_score = float(score_attributes(readings, current_template, names)["score"]) if current_template else None
    hint: dict[str, object] = {"best_position": best_key, "best_score": best_score, "current_score": current_score}
    if (
        best_key is not None
        and best_score is not None
        and current_score is not None
        and best_key != current
        and best_score - current_score >= 8
    ):
        hint["better_position"] = best_key
        hint["evidence"] = f"{best_key} 模板评分 {best_score:.0f}，当前 {current} 仅 {current_score:.0f}"
    return hint


def _player_payload(instance: PlayerInstance, player: Player | None, positions: dict[str, object] | None) -> dict[str, object]:
    name = player.full_name if player else f"#{instance.player_id}"
    return {
        "instance_id": instance.id,
        "name": name,
        "name_zh": resolve_player_name_zh(name) if player else None,
        "position": instance.position,
        "slot": slot_of(instance.position),
        "slot_name": SLOT_NAMES_ZH.get(slot_of(instance.position) or ""),
        "position_group": position_group(instance.position),
        "positions": positions or {},
    }


def _change_label(previous: PlayerSnapshot, current: PlayerSnapshot) -> str:
    if previous.ca is not None and current.ca is not None and current.ca > previous.ca:
        return "能力提升"
    if previous.ca is not None and current.ca is not None and current.ca < previous.ca:
        return "能力下降"
    if previous.market_value is not None and current.market_value is not None and current.market_value != previous.market_value:
        return "身价变化"
    if previous.minutes_played is not None and current.minutes_played is not None and current.minutes_played > previous.minutes_played:
        return "比赛经验增加"
    return "无显著变化"


def _classify(overall: float | None) -> str:
    if overall is None:
        return "unknown"
    if overall >= 1.0:
        return "fast"
    if overall >= 0.3:
        return "steady"
    if overall > -0.3:
        return "flat"
    return "declining"


def _stagnant(points: list[dict[str, object]]) -> bool:
    ca_values = [point["ca"] for point in points if point["ca"] is not None]
    if len(ca_values) < 3:
        return False
    months = _months_between(str(points[0]["date"]), str(points[-1]["date"]))
    return len(set(ca_values[-3:])) == 1 and months is not None and months >= 8


def _goal_contributions(snapshot: PlayerSnapshot) -> int | None:
    goals = snapshot.goals
    assists = snapshot.assists
    if goals is None and assists is None:
        return None
    return (goals or 0) + (assists or 0)


def _months_between(start: str, end: str) -> int | None:
    try:
        start_date = date.fromisoformat(start[:10])
        end_date = date.fromisoformat(end[:10])
    except ValueError:
        return None
    return (end_date.year - start_date.year) * 12 + (end_date.month - start_date.month)


def _delta(before: object, after: object) -> int | None:
    if before is None or after is None:
        return None
    return int(after) - int(before)  # type: ignore[call-overload]


def _attribute_trends(session: Session, snapshots: list[PlayerSnapshot]) -> dict[str, object]:
    """Average attribute value by category across canonical snapshots; never invents missing values."""
    if len(snapshots) < 2:
        return {"available": False, "reason": "至少需要 2 个独立 game_date", "categories": []}
    ids = [snapshot.id for snapshot in snapshots]
    rows = session.execute(
        select(
            PlayerAttributeValue.player_snapshot_id,
            PlayerAttribute.category,
            PlayerAttributeValue.value,
        )
        .join(PlayerAttribute, PlayerAttribute.id == PlayerAttributeValue.attribute_id)
        .where(PlayerAttributeValue.player_snapshot_id.in_(ids))
    ).all()
    by_snapshot_category: dict[tuple[int, str], list[float]] = {}
    for snapshot_id, category, value in rows:
        by_snapshot_category.setdefault((snapshot_id, category), []).append(float(value))
    categories = sorted({category for _, category in by_snapshot_category})
    result = []
    for category in categories:
        series = []
        for snapshot in snapshots:
            values = by_snapshot_category.get((snapshot.id, category), [])
            series.append({
                "date": (snapshot.game_date or snapshot.observed_at.date()).isoformat(),
                "snapshot_id": snapshot.id,
                "average": round(sum(values) / len(values), 3) if values else None,
                "count": len(values),
            })
        present = [item for item in series if item["average"] is not None]
        delta = round(present[-1]["average"] - present[0]["average"], 3) if len(present) >= 2 else None
        result.append({"category": category, "points": series, "delta": delta})
    return {
        "available": bool(result),
        "reason": None if result else "没有属性数据",
        "categories": result,
    }
