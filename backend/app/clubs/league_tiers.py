"""联赛分级：五大联赛判定（V6.6.4）。

转会动态、转会记录、转会事件都按“五大联赛优先”排序：涉及英超、西甲、意甲、德甲、
法甲俱乐部的记录排在前面，其余记录保持原来的日期/金额顺序。判定只依据
``Club.league`` 的中文名（爆棚/官方译名），不做任何推断。
"""

from __future__ import annotations

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.sql.elements import ColumnElement

from ..models import Club

# 游戏内联赛中文名（爆棚/官方译名）的稳定片段；带“足球”的完整译名也能命中。
BIG_FIVE_PATTERNS: tuple[str, ...] = (
    "英格兰超级联赛",
    "英格兰足球超级联赛",
    "西班牙足球甲级联赛",
    "西班牙甲级联赛",
    "意大利足球甲级联赛",
    "意大利甲级联赛",
    "德国足球甲级联赛",
    "德国甲级联赛",
    "法国足球甲级联赛",
    "法国甲级联赛",
)

# 英文安装同等支持；只做整名匹配，避免 “Liga MX” 之类误判。
BIG_FIVE_ENGLISH: frozenset[str] = frozenset(
    {"premier league", "english premier division", "la liga", "serie a", "bundesliga", "ligue 1"}
)


def is_big_five_league(league: str | None) -> bool:
    """联赛名是否属于五大联赛。"""
    if not league:
        return False
    text = league.strip()
    if text.lower() in BIG_FIVE_ENGLISH:
        return True
    return any(pattern in text for pattern in BIG_FIVE_PATTERNS)


def _league_condition(save_id: int | None = None):  # noqa: ANN202 - SQLAlchemy expression
    """五大联赛俱乐部的筛选条件；按存档收窄，避免同名俱乐部的跨存档脏数据。"""
    league_match = or_(
        *[Club.league.like(f"%{pattern}%") for pattern in BIG_FIVE_PATTERNS],
        func.lower(Club.league).in_(sorted(BIG_FIVE_ENGLISH)),
    )
    if save_id is None:
        return league_match
    return and_(league_match, Club.fm_save_id == save_id)


def big_five_case(model, save_id: int | None = None) -> ColumnElement[int]:  # noqa: ANN001
    """SQL 排序用：记录涉及五大联赛俱乐部时为 1，否则 0。

    同时按俱乐部 ID 与俱乐部名匹配：转会记录可能只保存了俱乐部名，同一俱乐部在
    名册里也可能有多行（部分行没有联赛）。
    """
    club_ids = select(Club.id).where(_league_condition(save_id))
    club_names = select(Club.name).where(_league_condition(save_id))
    # 转会候选（TransferCandidate）没有俱乐部名快照列，只按 ID 匹配。
    conditions = [model.from_club_id.in_(club_ids), model.to_club_id.in_(club_ids)]
    if hasattr(model, "from_club_name"):
        conditions.append(model.from_club_name.in_(club_names))
    if hasattr(model, "to_club_name"):
        conditions.append(model.to_club_name.in_(club_names))
    return case((or_(*conditions), 1), else_=0)


def big_five_club_names(session, save_id: int | None = None) -> set[str]:  # noqa: ANN001
    """五大联赛俱乐部名称集合（给无 ID 的转会记录打标）。"""
    rows = session.scalars(select(Club.name).where(_league_condition(save_id))).all()
    return {str(name) for name in rows if name}
