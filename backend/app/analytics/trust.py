"""Global data-trust summary (V4.2.1 P3).

Every key conclusion in the product must be able to answer three questions:

1. where does the value come from (verified source / computed / rule-generated);
2. how much of the save it covers, and therefore whether a precise claim is allowed;
3. whether the value is missing, insufficient, anomalous or simply unavailable.

This module computes one read-only, save-scoped summary. It never fills unknown values with
zeros and never mixes saves: every query filters ``fm_save_id`` explicitly.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models import (
    Club,
    DataSource,
    PlayerAttributeValue,
    PlayerInstance,
    PlayerObservationCanonical,
    PlayerSnapshot,
    PlayerStatistic,
    Transfer,
)
from ..utils import iso
from .players import latest_snapshot_subquery

#: Trust vocabulary shared by the API and the frontend badges.
TRUST_STATES = (
    "verified",      # 来源直接提供，且覆盖足够
    "computed",      # 由已验证数据计算得出
    "rule",          # 规则/阈值生成的结论
    "missing",       # 字段整体缺失
    "insufficient",  # 有值但样本或覆盖率不足
    "anomaly",       # 数值自相矛盾，需人工确认
    "unavailable",   # 当前存档没有可用于判断的数据
)

#: Coverage thresholds: below ``MISSING_BELOW`` the field is treated as missing rather than partial.
VERIFIED_AT = 0.9
MISSING_BELOW = 0.5

_CANONICAL_ALLOWED = ("resolved", "resolved_auto", "resolved_manual")
_REAL_SOURCES = {"fm27_live_reader", "fm_save_parser", "fmsuperscout"}


def _coverage_state(available: int, total: int) -> str:
    """Map a field coverage ratio onto the trust vocabulary."""
    if total <= 0:
        return "unavailable"
    if available <= 0:
        return "missing"
    ratio = available / total
    if ratio >= VERIFIED_AT:
        return "verified"
    if ratio >= MISSING_BELOW:
        return "insufficient"
    return "missing"


def _metric(
    key: str,
    label: str,
    state: str,
    *,
    available: int | None,
    total: int | None,
    source: str,
    detail: str,
) -> dict[str, Any]:
    coverage = round(available / total, 4) if available is not None and total else None
    return {
        "key": key,
        "label": label,
        "state": state,
        "available": available,
        "total": total,
        "coverage": coverage,
        "source": source,
        "detail": detail,
    }


def _history_players(session: Session, save_id: int) -> int:
    """Players with at least two distinct observation dates (the basis of any growth claim)."""
    dates = func.count(
        func.distinct(func.coalesce(PlayerSnapshot.game_date, func.date(PlayerSnapshot.observed_at)))
    )
    grouped = (
        select(PlayerSnapshot.player_instance_id)
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(PlayerInstance.fm_save_id == save_id)
        .group_by(PlayerSnapshot.player_instance_id)
        .having(dates >= 2)
        .subquery()
    )
    return int(session.scalar(select(func.count()).select_from(grouped)) or 0)


def _canonical_growth_players(session: Session, save_id: int) -> int:
    """Players with at least two usable canonical points (the basis of the development board)."""
    grouped = (
        select(PlayerObservationCanonical.player_instance_id)
        .where(
            PlayerObservationCanonical.fm_save_id == save_id,
            PlayerObservationCanonical.status.in_(_CANONICAL_ALLOWED),
        )
        .group_by(PlayerObservationCanonical.player_instance_id)
        .having(func.count() >= 2)
        .subquery()
    )
    return int(session.scalar(select(func.count()).select_from(grouped)) or 0)


def data_trust_summary(session: Session, save_id: int) -> dict[str, Any]:
    """Read-only trust summary for one save; all counts are scoped to that save."""
    total_players = int(
        session.scalar(
            select(func.count()).select_from(PlayerInstance).where(PlayerInstance.fm_save_id == save_id)
        )
        or 0
    )
    base = latest_snapshot_subquery()
    row = session.execute(
        select(
            func.count(base.c.snapshot_id),
            func.count(base.c.ca),
            func.count(base.c.pa),
            func.count(base.c.market_value),
            func.count(base.c.contract_end),
            func.count(base.c.club_id),
        ).where(base.c.fm_save_id == save_id)
    ).one()
    latest_total = int(row[0] or 0)
    ca_count = int(row[1] or 0)
    pa_count = int(row[2] or 0)
    value_count = int(row[3] or 0)
    contract_count = int(row[4] or 0)
    club_count = int(row[5] or 0)

    anomalies = int(
        session.scalar(
            select(func.count())
            .select_from(base)
            .where(
                base.c.fm_save_id == save_id,
                or_(
                    base.c.ca < 0,
                    base.c.ca > 200,
                    base.c.pa < 0,
                    base.c.pa > 200,
                    (base.c.ca.is_not(None)) & (base.c.pa.is_not(None)) & (base.c.ca > base.c.pa),
                    base.c.market_value < 0,
                ),
            )
        )
        or 0
    )
    transfer_only = int(
        session.scalar(
            select(func.count(func.distinct(PlayerInstance.id)))
            .select_from(PlayerInstance)
            .where(
                PlayerInstance.fm_save_id == save_id,
                ~select(PlayerSnapshot.id)
                .where(PlayerSnapshot.player_instance_id == PlayerInstance.id)
                .exists(),
                select(Transfer.id)
                .where(
                    Transfer.player_instance_id == PlayerInstance.id,
                    Transfer.fm_save_id == save_id,
                )
                .exists(),
            )
        )
        or 0
    )
    transfers = int(
        session.scalar(select(func.count()).select_from(Transfer).where(Transfer.fm_save_id == save_id)) or 0
    )
    clubs = int(session.scalar(select(func.count()).select_from(Club).where(Club.fm_save_id == save_id)) or 0)
    statistics = int(
        session.scalar(
            select(func.count())
            .select_from(PlayerStatistic)
            .join(PlayerInstance, PlayerInstance.id == PlayerStatistic.player_instance_id)
            .where(PlayerInstance.fm_save_id == save_id)
        )
        or 0
    )
    has_attributes = (
        session.scalar(
            select(PlayerAttributeValue.id)
            .join(PlayerSnapshot, PlayerSnapshot.id == PlayerAttributeValue.player_snapshot_id)
            .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
            .where(PlayerInstance.fm_save_id == save_id)
            .limit(1)
        )
        is not None
    )
    history_players = _history_players(session, save_id)
    growth_players = _canonical_growth_players(session, save_id)
    sources = [
        {"source": source.source, "records": int(source.record_count or 0)}
        for source in session.scalars(select(DataSource).where(DataSource.fm_save_id == save_id))
    ]
    real_records = sum(
        item["records"] for item in sources if item["source"] in _REAL_SOURCES and item["records"] > 0
    )
    synthetic_records = sum(
        item["records"] for item in sources if item["source"] == "synthetic_fixture" and item["records"] > 0
    )

    if total_players == 0:
        states = [
            _metric("players", "球员总数", "unavailable", available=0, total=0, source="—", detail="当前存档没有球员数据")
        ]
        return {
            "save_id": save_id,
            "generated_at": iso(datetime.now(timezone.utc)),
            "is_demo": False,
            "sources": sources,
            "players": 0,
            "players_with_snapshot": 0,
            "transfer_only_players": 0,
            "thresholds": {"verified_at": VERIFIED_AT, "missing_below": MISSING_BELOW},
            "metrics": states,
            "notes": ["当前存档没有任何球员记录，所有指标均为不可用。"],
        }

    capacity_state = _coverage_state(min(ca_count, pa_count), latest_total)
    metrics = [
        _metric(
            "ca_pa",
            "CA / PA（当前能力 / 潜力）",
            capacity_state,
            available=min(ca_count, pa_count),
            total=latest_total,
            source="FM27 导出字段（只读）",
            detail=f"CA {ca_count}/{latest_total}，PA {pa_count}/{latest_total}；缺失保持 NULL，不按 0 处理。",
        ),
        _metric(
            "market_value",
            "身价",
            _coverage_state(value_count, latest_total),
            available=value_count,
            total=latest_total,
            source="FM27 导出字段（只读）",
            detail="身价用于估值与 ROI；覆盖率不足时结论会标注适用范围。",
        ),
        _metric(
            "contract",
            "合同到期日",
            _coverage_state(contract_count, latest_total),
            available=contract_count,
            total=latest_total,
            source="FM27 导出字段（只读）",
            detail="合同缺失的球员不参与到期风险排序。",
        ),
        _metric(
            "club_link",
            "俱乐部归属",
            _coverage_state(club_count, latest_total),
            available=club_count,
            total=latest_total,
            source="Reader 俱乐部解析 + 人工确认",
            detail=f"已解析 {club_count}/{latest_total}；未解析的球员不计入阵容深度与俱乐部画像。",
        ),
        _metric(
            "history",
            "历史快照（≥ 2 个 game_date）",
            "computed" if history_players else "insufficient",
            available=history_players,
            # 快照覆盖率的分母是“有快照球员”，不是全部身份实例；否则 2,133 名仅转会引用球员会稀释它。
            total=latest_total,
            source="多次扫描累计",
            detail="成长率、趋势与预测都要求至少两个独立观测日期；只有一个日期时是数据不足，不是零成长。",
        ),
        _metric(
            "growth",
            "成长结论（canonical 可用点 ≥ 2）",
            "rule" if growth_players else "insufficient",
            available=growth_players,
            total=latest_total,
            source="Canonical 治理 + 成长规则",
            detail="只有通过 canonical 选择且至少两个观测点的球员才生成成长排名；不足时显示「历史观察不足」。",
        ),
        _metric(
            "attributes",
            "属性明细",
            "verified" if has_attributes else "missing",
            available=None,
            total=None,
            source="FM27 导出字段（只读）",
            detail="属性值用于位置评分；缺失时不生成精确位置分。",
        ),
        _metric(
            "statistics",
            "比赛统计",
            "verified" if statistics else "missing",
            available=statistics,
            total=total_players,
            source="赛季统计导出",
            detail="当前来源/读取器没有上报比赛统计时标记为未读取，不得用 0 场或示例数据代替。",
        ),
        _metric(
            "transfers",
            "转会记录",
            "verified" if transfers else "missing",
            available=transfers,
            total=None,
            source="转会历史导入",
            detail="没有转会记录时，转会复盘与引援历史结论不可用。",
        ),
        _metric(
            "clubs",
            "俱乐部目录",
            "verified" if clubs else "missing",
            available=clubs,
            total=None,
            source="Reader 俱乐部表",
            detail="俱乐部目录存在不代表球员已经归属；归属看「俱乐部归属」一项。",
        ),
        _metric(
            "integrity",
            "数值一致性",
            "anomaly" if anomalies else "verified",
            available=latest_total - anomalies,
            total=latest_total,
            source="导入校验",
            detail=f"{anomalies} 名球员存在 CA>PA 或越界数值；这些球员的结论需要人工确认。",
        ),
    ]

    notes: list[str] = []
    if synthetic_records and not real_records:
        notes.append("当前展示的是演示数据，不能用于真实决策。")
    if real_records and synthetic_records:
        notes.append("真实数据与演示数据同时存在；页面按来源标注，绝不混合结论。")
    if history_players == 0:
        notes.append("所有球员都只有一个观测日期：不生成成长率与趋势排名。")
    if growth_players == 0 and history_players > 0:
        notes.append("存在多日期快照，但 canonical 尚未覆盖：成长榜单为空是治理结果，不是零成长。")
    if club_count / max(latest_total, 1) < MISSING_BELOW:
        notes.append("大多数球员没有俱乐部归属：阵容深度与俱乐部画像只覆盖已解析的部分。")
    if transfer_only:
        notes.append(
            f"球员身份档案 {total_players} 人，其中有快照 {latest_total} 人；"
            f"{transfer_only} 人只被转会历史引用、尚无球员快照，不计入字段覆盖率。"
        )

    return {
        "save_id": save_id,
        "generated_at": iso(datetime.now(timezone.utc)),
        "is_demo": synthetic_records > 0 and real_records == 0,
        "sources": sources,
        "players": total_players,
        "players_with_snapshot": latest_total,
        "transfer_only_players": transfer_only,
        "thresholds": {"verified_at": VERIFIED_AT, "missing_below": MISSING_BELOW},
        "metrics": metrics,
        "notes": notes,
    }
