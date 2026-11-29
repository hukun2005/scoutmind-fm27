"""历史快照 → canonical → 成长分析的只读链路审计（V4.2.2）。

逐层统计“原始快照 → 可用观测点 → 可分析球员”，并给出每个被排除球员的原因分桶。
只读、不修改任何表；供 ``/data-quality/history-pipeline`` 与发展榜单空状态诊断使用。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import PlayerInstance, PlayerObservationCanonical, PlayerSnapshot
from .development import _CANONICAL_ALLOWED, _snapshot_date_expr

#: 参与成长计算所需的独立游戏日期数。
MIN_POINTS = 2


def _count(session: Session, stmt) -> int:
    return int(session.scalar(stmt) or 0)


def audit(session: Session, save_id: int) -> dict[str, Any]:
    """逐层计数并给出排除原因；所有口径与 ``development.development_board`` 一致。"""
    raw_snapshots = _count(
        session,
        select(func.count())
        .select_from(PlayerSnapshot)
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(PlayerInstance.fm_save_id == save_id),
    )
    with_game_date = _count(
        session,
        select(func.count())
        .select_from(PlayerSnapshot)
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(PlayerInstance.fm_save_id == save_id, PlayerSnapshot.game_date.is_not(None)),
    )
    distinct_game_dates = _count(
        session,
        select(func.count(func.distinct(PlayerSnapshot.game_date)))
        .select_from(PlayerSnapshot)
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(PlayerInstance.fm_save_id == save_id, PlayerSnapshot.game_date.is_not(None)),
    )
    distinct_observation_days = _count(
        session,
        select(func.count(func.distinct(func.date(PlayerSnapshot.observed_at))))
        .select_from(PlayerSnapshot)
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(PlayerInstance.fm_save_id == save_id),
    )
    instances_with_snapshots = _count(
        session,
        select(func.count(func.distinct(PlayerSnapshot.player_instance_id)))
        .select_from(PlayerSnapshot)
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(PlayerInstance.fm_save_id == save_id),
    )

    raw_multi_players = _count(
        session,
        select(func.count())
        .select_from(
            select(PlayerSnapshot.player_instance_id)
            .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
            .where(PlayerInstance.fm_save_id == save_id)
            .group_by(PlayerSnapshot.player_instance_id)
            .having(func.count() >= MIN_POINTS)
            .subquery()
        ),
    )
    multi_game_date_players = _count(
        session,
        select(func.count())
        .select_from(
            select(PlayerSnapshot.player_instance_id)
            .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
            .where(PlayerInstance.fm_save_id == save_id, PlayerSnapshot.game_date.is_not(None))
            .group_by(PlayerSnapshot.player_instance_id)
            .having(func.count(func.distinct(PlayerSnapshot.game_date)) >= MIN_POINTS)
            .subquery()
        ),
    )

    canonical_rows = _count(
        session,
        select(func.count()).select_from(PlayerObservationCanonical).where(
            PlayerObservationCanonical.fm_save_id == save_id
        ),
    )
    status_rows = session.execute(
        select(PlayerObservationCanonical.status, func.count())
        .where(PlayerObservationCanonical.fm_save_id == save_id)
        .group_by(PlayerObservationCanonical.status)
    ).all()
    by_status = {str(status): int(count) for status, count in status_rows}
    players_with_canonical = _count(
        session,
        select(func.count(func.distinct(PlayerObservationCanonical.player_instance_id))).where(
            PlayerObservationCanonical.fm_save_id == save_id
        ),
    )

    snapshot_date = _snapshot_date_expr()
    canonical_eligible = _count(
        session,
        select(func.count())
        .select_from(
            select(PlayerObservationCanonical.player_instance_id)
            .join(PlayerInstance, PlayerInstance.id == PlayerObservationCanonical.player_instance_id)
            .join(PlayerSnapshot, PlayerSnapshot.id == PlayerObservationCanonical.canonical_snapshot_id)
            .where(
                PlayerObservationCanonical.fm_save_id == save_id,
                PlayerInstance.fm_save_id == save_id,
                PlayerObservationCanonical.status.in_(_CANONICAL_ALLOWED),
                snapshot_date == PlayerObservationCanonical.game_date,
            )
            .group_by(PlayerObservationCanonical.player_instance_id)
            .having(func.count() >= MIN_POINTS)
            .subquery()
        ),
    )
    legacy_scope = (
        select(PlayerSnapshot.player_instance_id)
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(PlayerInstance.fm_save_id == save_id)
    )
    if canonical_rows:
        # 有 canonical 的球员必须走 canonical 判定，不能再按原始快照数量算作可分析。
        legacy_scope = legacy_scope.where(
            ~select(PlayerObservationCanonical.id)
            .where(
                PlayerObservationCanonical.fm_save_id == save_id,
                PlayerObservationCanonical.player_instance_id == PlayerSnapshot.player_instance_id,
            )
            .exists()
        )
    legacy_eligible = _count(
        session,
        select(func.count())
        .select_from(
            legacy_scope.group_by(PlayerSnapshot.player_instance_id)
            .having(func.count(func.distinct(_snapshot_date_expr())) >= MIN_POINTS)
            .subquery()
        ),
    )

    eligible_players = canonical_eligible + legacy_eligible
    single_game_date_players = max(raw_multi_players - multi_game_date_players, 0)
    unresolved_multi_date = max(multi_game_date_players - canonical_eligible - legacy_eligible, 0)

    dates = [
        row.isoformat()
        for row in session.scalars(
            select(PlayerSnapshot.game_date)
            .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
            .where(PlayerInstance.fm_save_id == save_id, PlayerSnapshot.game_date.is_not(None))
            .group_by(PlayerSnapshot.game_date)
            .order_by(PlayerSnapshot.game_date.desc())
            .limit(10)
        )
    ]

    layers = {
        "raw_snapshots": raw_snapshots,
        "snapshots_with_game_date": with_game_date,
        "snapshots_without_game_date": raw_snapshots - with_game_date,
        "distinct_game_dates": distinct_game_dates,
        "distinct_real_world_observation_days": distinct_observation_days,
        "instances_with_snapshots": instances_with_snapshots,
        "instances_with_two_or_more_rights": raw_multi_players,
        "instances_with_two_or_more_game_dates": multi_game_date_players,
        "canonical_rows": canonical_rows,
        "players_with_canonical_rows": players_with_canonical,
        "players_with_two_or_more_canonical_points": canonical_eligible,
        "players_eligible_legacy_fallback": legacy_eligible,
        "players_eligible_for_growth": eligible_players,
    }
    excluded = {
        "single_game_date_only": single_game_date_players,
        "multi_game_date_but_no_usable_canonical": unresolved_multi_date,
        "never_had_two_snapshots": max(instances_with_snapshots - raw_multi_players, 0),
    }
    return {
        "save_id": save_id,
        "layers": layers,
        "canonical_status": by_status,
        "excluded": excluded,
        "game_dates": dates,
        "algorithm_version": "history-pipeline-1",
        "note": (
            "原始快照数不等于可用观测点：只有同一球员在**不同游戏日期**上的快照才能构成成长时间线；"
            "observed_at 是现实采集时间，不能当作游戏日期。"
        ),
    }


def diagnose_empty(session: Session, save_id: int) -> dict[str, Any]:
    """发展榜单为空时给出可执行的原因，而不是只返回 total=0。"""
    data = audit(session, save_id)
    layers = data["layers"]
    if layers["raw_snapshots"] == 0:
        code, message = "no_snapshots", "该存档还没有任何球员快照，先完成一次扫描或导入。"
    elif layers["distinct_game_dates"] <= 1:
        code, message = (
            "single_game_date",
            f"全部 {layers['raw_snapshots']} 条快照都落在同一个游戏日期"
            f"（{data['game_dates'][0] if data['game_dates'] else '未知'}）。"
            "同一游戏日的重复扫描只算一个观测点，必须推进游戏日期后再次扫描才能形成成长时间线。",
        )
    elif layers["instances_with_two_or_more_game_dates"] == 0:
        code, message = (
            "one_point_per_player",
            "没有任何球员在不同游戏日期上被观测两次，无法计算成长速率。",
        )
    elif layers["players_eligible_for_growth"] == 0:
        code, message = (
            "canonical_conflict",
            "存在多个游戏日期的观测，但 canonical 观测点不足（多为同日冲突待人工确认），暂不能进入成长分析。",
        )
    else:
        code, message = (
            "eligible_players_exist",
            "存在可分析球员；若榜单为空，是当前年龄等筛选条件把结果全部过滤掉了。",
        )
    return {"code": code, "message": message, **data}
