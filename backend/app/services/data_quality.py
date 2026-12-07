"""Field-level data-quality report (V6.5 data-quality closure).

The product already has three different views of the same data:

* ``analytics.trust`` – coarse coverage states for the dashboard;
* ``quality.rules`` – rule findings (missing values, duplicates, conflicts);
* ``history_pipeline`` – raw snapshot → canonical → growth exclusions.

This module adds the missing field-level contract. It answers, for each field and each of the
five data layers:

1. how many values the save actually has (coverage);
2. how many of those values pass format/range/enum checks (format validity);
3. how many have an independently confirmed source (source confirmation) and how many were
   cross-checked against a second observation (currently zero – we do not invent a second source);
4. whether the field may be used by AI analysis, and for which scope.

It is read-only, save-scoped and never turns an unknown value into zero.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from ..analytics.players import latest_snapshot_subquery
from ..models import (
    Club,
    ImportJob,
    LoanRecord,
    PlayerAttributeValue,
    PlayerInstance,
    PlayerObservationCanonical,
    PlayerSnapshot,
    PlayerStatistic,
    PlayerUidObservation,
    SquadAssignment,
    Transfer,
    TransferClause,
    TransferPaymentInstallment,
)
from ..utils import iso

#: The seven states shared with the data-quality panel.
STATUS_VALID = "VALID"
STATUS_PARTIAL = "PARTIAL"
STATUS_MISSING = "MISSING"
STATUS_NOT_READ = "NOT_READ"
STATUS_INVALID = "INVALID"
STATUS_STALE = "STALE"
STATUS_NOT_APPLICABLE = "NOT_APPLICABLE"

STATUS_VOCABULARY: dict[str, str] = {
    STATUS_VALID: "已读取且通过格式/范围校验",
    STATUS_PARTIAL: "部分数据可读；缺失部分保持 NULL，结论只覆盖已读部分",
    STATUS_MISSING: "来源明确没有该值；未知不按 0 处理",
    STATUS_NOT_READ: "来源/读取器没有提供该字段，尚未读取",
    STATUS_INVALID: "已读取但越界或自相矛盾，需人工复核",
    STATUS_STALE: "数据曾经可读，但已落后于当前存档",
    STATUS_NOT_APPLICABLE: "该存档/该业务范围不适用",
}

RATE_DEFINITIONS: dict[str, str] = {
    "coverage_rate": "非空值 / 适用范围（业务分母）",
    "format_valid_rate": "通过格式/范围/关系校验的值 / 非空值",
    "authenticity_rate": "有第二来源或游戏内页面交叉确认的值 / 非空值（当前没有第二来源，保持 0）",
    "ai_eligible_rate": "AI 可用值 / 适用范围；无来源、未解析或未验证的字段不计入",
}

#: Sources that can provide a trustworthy player snapshot.
REAL_SOURCES = ("fm27_live_reader", "fm_save_parser", "fmsuperscout")

#: Adapters that explicitly do not expose a season-statistics block.
STATISTICS_UNSUPPORTED_SOURCES = ("fmsuperscout", "fm_save_parser")


def _pct(value: int | None, total: int | None) -> float | None:
    if value is None or not total:
        return None
    return round(value / total, 4)


def _status(
    *,
    available: int,
    invalid: int,
    total: int,
    not_read: bool = False,
) -> str:
    """Map counts onto the panel vocabulary. Zero always means "none read", never "zero value"."""
    if total <= 0:
        return STATUS_NOT_APPLICABLE
    if not_read:
        return STATUS_NOT_READ
    if available <= 0:
        return STATUS_MISSING
    if invalid >= available:
        return STATUS_INVALID
    if available < total or invalid > 0:
        return STATUS_PARTIAL
    return STATUS_VALID


def _field(
    key: str,
    label: str,
    *,
    status: str,
    available: int,
    total: int,
    valid: int,
    source_confirmed: int,
    cross_checked: int,
    ai_eligible: int,
    source: str,
    source_version: str | None,
    observed_date: str | None,
    updated_at: str | None,
    scope: str,
    reason: str,
) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "status": status,
        "available": available,
        "total": total,
        "coverage_rate": _pct(available, total),
        "format_valid": valid,
        "format_valid_rate": _pct(valid, available),
        "source_confirmed": source_confirmed,
        "source_confirmed_rate": _pct(source_confirmed, available),
        "cross_checked": cross_checked,
        "authenticity_rate": _pct(cross_checked, available),
        "ai_eligible": ai_eligible,
        "ai_eligible_rate": _pct(ai_eligible, total),
        "ai_status": "ELIGIBLE" if ai_eligible else ("INELIGIBLE" if total else STATUS_NOT_APPLICABLE),
        "source": source,
        "source_version": source_version,
        "observed_date": observed_date,
        "updated_at": updated_at,
        "scope": scope,
        "reason": reason,
    }


def _latest_row(session: Session, save_id: int) -> tuple[Any, int, int]:
    """Aggregate the latest snapshot of every instance.

    Returns ``(row, latest_total, instance_total)``. ``latest_total`` counts instances that have a
    readable latest snapshot; ``instance_total`` counts every save-local player instance, including
    transfer-only identity stubs.
    """
    base = latest_snapshot_subquery()
    row = session.execute(
        select(
            func.count(base.c.snapshot_id),
            func.count(base.c.ca),
            func.count(base.c.pa),
            func.count(base.c.market_value),
            func.count(base.c.wage),
            func.count(base.c.contract_end),
            func.count(base.c.club_id),
            func.count(base.c.position),
            func.count(base.c.age),
            func.count(base.c.contract_fields_json),
            func.count(base.c.appearances),
            func.count(base.c.minutes_played),
            func.sum(case((base.c.game_date.is_not(None), 1), else_=0)),
            func.sum(case(((base.c.ca < 1) | (base.c.ca > 200), 1), else_=0)),
            func.sum(case(((base.c.pa < 1) | (base.c.pa > 200), 1), else_=0)),
            func.sum(
                case(
                    (
                        base.c.ca.is_not(None)
                        & base.c.pa.is_not(None)
                        & (base.c.ca > base.c.pa),
                        1,
                    ),
                    else_=0,
                )
            ),
            func.sum(case((base.c.market_value < 0, 1), else_=0)),
        ).where(base.c.fm_save_id == save_id)
    ).one()
    instance_total = int(
        session.scalar(
            select(func.count()).select_from(PlayerInstance).where(PlayerInstance.fm_save_id == save_id)
        )
        or 0
    )
    return row, int(row[0] or 0), instance_total


def _uid_conflicts(session: Session, save_id: int) -> dict[str, int]:
    """Save-local UID reuse: same UID, different player identities."""
    duplicate_uids = (
        select(PlayerInstance.save_local_uid)
        .where(PlayerInstance.fm_save_id == save_id)
        .group_by(PlayerInstance.save_local_uid)
        .having(func.count() > 1)
        .subquery()
    )
    groups = int(
        session.scalar(select(func.count()).select_from(duplicate_uids)) or 0
    )
    rows = int(
        session.scalar(
            select(func.count())
            .select_from(PlayerInstance)
            .where(
                PlayerInstance.fm_save_id == save_id,
                PlayerInstance.save_local_uid.in_(select(duplicate_uids.c.save_local_uid)),
            )
        )
        or 0
    )
    conflicting = int(
        session.scalar(
            select(func.count())
            .select_from(
                select(PlayerInstance.save_local_uid)
                .where(PlayerInstance.fm_save_id == save_id)
                .group_by(PlayerInstance.save_local_uid)
                .having(func.count(func.distinct(PlayerInstance.player_id)) > 1)
                .subquery()
            )
        )
        or 0
    )
    distinct_uids = int(
        session.scalar(
            select(func.count(func.distinct(PlayerInstance.save_local_uid))).where(
                PlayerInstance.fm_save_id == save_id
            )
        )
        or 0
    )
    return {
        "distinct_uids": distinct_uids,
        "duplicate_uid_groups": groups,
        "duplicate_uid_rows": rows,
        "conflicting_uid_groups": conflicting,
    }


def _history(session: Session, save_id: int) -> dict[str, int]:
    date_expr = func.coalesce(PlayerSnapshot.game_date, func.date(PlayerSnapshot.observed_at))
    grouped = (
        select(
            PlayerSnapshot.player_instance_id,
            func.count(func.distinct(date_expr)).label("dates"),
        )
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(PlayerInstance.fm_save_id == save_id)
        .group_by(PlayerSnapshot.player_instance_id)
        .subquery()
    )
    multi = int(
        session.scalar(
            select(func.count()).select_from(grouped).where(grouped.c.dates >= 2)
        )
        or 0
    )
    dates = int(
        session.scalar(
            select(func.count(func.distinct(date_expr)))
            .select_from(PlayerSnapshot)
            .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
            .where(PlayerInstance.fm_save_id == save_id)
        )
        or 0
    )
    canonical = int(
        session.scalar(
            select(func.count())
            .select_from(PlayerObservationCanonical)
            .where(PlayerObservationCanonical.fm_save_id == save_id)
        )
        or 0
    )
    observations = int(
        session.scalar(
            select(func.count())
            .select_from(PlayerUidObservation)
            .where(PlayerUidObservation.fm_save_id == save_id)
        )
        or 0
    )
    return {
        "distinct_game_dates": dates,
        "players_with_two_dates": multi,
        "canonical_rows": canonical,
        "uid_observation_rows": observations,
    }


def _transfer_counts(session: Session, save_id: int) -> dict[str, int]:
    row = session.execute(
        select(
            func.count(Transfer.id),
            func.sum(case((Transfer.status == "completed", 1), else_=0)),
            func.sum(case((Transfer.status == "pending", 1), else_=0)),
            func.sum(case((Transfer.status == "agreed", 1), else_=0)),
            func.sum(
                case(
                    (and_(Transfer.status == "completed", Transfer.base_fee.is_not(None)), 1),
                    else_=0,
                )
            ),
            func.sum(
                case(
                    (and_(Transfer.status == "completed", Transfer.base_fee.is_(None)), 1),
                    else_=0,
                )
            ),
            func.sum(case((Transfer.currency == "UNKNOWN", 1), else_=0)),
            func.sum(case((Transfer.learning_eligible.is_(True), 1), else_=0)),
            func.sum(case((Transfer.terms_status.in_(("READ_COMPLETE", "CONFIRMED_NONE")), 1), else_=0)),
            func.sum(case((Transfer.terms_status == "CONFIRMED_NONE", 1), else_=0)),
        ).where(Transfer.fm_save_id == save_id)
    ).one()
    total = int(row[0] or 0)
    return {
        "total": total,
        "completed": int(row[1] or 0),
        "pending": int(row[2] or 0),
        "agreed": int(row[3] or 0),
        "completed_fee_known": int(row[4] or 0),
        "completed_fee_unknown": int(row[5] or 0),
        "unknown_currency": int(row[6] or 0),
        "learning_eligible": int(row[7] or 0),
        "terms_read": int(row[8] or 0),
        "terms_confirmed_none": int(row[9] or 0),
    }


def field_quality_report(session: Session, save_id: int) -> dict[str, Any]:
    """Read-only field report for the five data layers of one save."""
    row, latest_total, instance_total = _latest_row(session, save_id)
    (
        snapshot_count,
        ca_count,
        pa_count,
        value_count,
        wage_count,
        contract_count,
        club_count,
        position_count,
        age_count,
        contract_detail_count,
        appearance_count,
        minutes_count,
        game_date_count,
        ca_invalid,
        pa_invalid,
        ca_pa_invalid,
        value_invalid,
    ) = [int(value or 0) for value in row]

    if latest_total == 0:
        return {
            "save_id": save_id,
            "generated_at": iso(datetime.now(timezone.utc)),
            "status_vocabulary": STATUS_VOCABULARY,
            "rate_definitions": RATE_DEFINITIONS,
            "denominators": {
                "player_instances": instance_total,
                "players_with_snapshot": 0,
                "players_without_snapshot": instance_total,
                "transfer_only_players": 0,
                "latest_snapshot_players": 0,
                "distinct_game_dates": 0,
                "players_with_two_dates": 0,
                "statistics_rows": 0,
                "verified_game_dates": 0,
                "latest_snapshot_rows": 0,
                "canonical_rows": 0,
                "uid_observation_rows": 0,
            },
            "uid": {
                "distinct_uids": 0,
                "duplicate_uid_groups": 0,
                "duplicate_uid_rows": 0,
                "conflicting_uid_groups": 0,
            },
            "layers": [],
            "notes": ["当前存档没有球员快照；所有字段均为不可用，而不是 0。"],
        }

    transfer_only = int(
        session.scalar(
            select(func.count(func.distinct(PlayerInstance.id)))
            .select_from(PlayerInstance)
            .where(
                PlayerInstance.fm_save_id == save_id,
                PlayerInstance.latest_snapshot_id.is_(None),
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
    uid = _uid_conflicts(session, save_id)
    history = _history(session, save_id)
    transfer = _transfer_counts(session, save_id)

    dangling_club = int(
        session.scalar(
            select(func.count())
            .select_from(PlayerInstance)
            .join(PlayerSnapshot, PlayerSnapshot.id == PlayerInstance.latest_snapshot_id)
            .outerjoin(
                Club,
                and_(Club.id == PlayerSnapshot.club_id, Club.fm_save_id == save_id),
            )
            .where(
                PlayerInstance.fm_save_id == save_id,
                PlayerSnapshot.club_id.is_not(None),
                Club.id.is_(None),
            )
        )
        or 0
    )
    attribute_players = int(
        session.scalar(
            select(func.count(func.distinct(PlayerSnapshot.player_instance_id)))
            .select_from(PlayerSnapshot)
            .join(PlayerAttributeValue, PlayerAttributeValue.player_snapshot_id == PlayerSnapshot.id)
            .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
            .where(PlayerInstance.fm_save_id == save_id)
        )
        or 0
    )
    statistics_rows = int(
        session.scalar(
            select(func.count())
            .select_from(PlayerStatistic)
            .join(PlayerInstance, PlayerInstance.id == PlayerStatistic.player_instance_id)
            .where(PlayerInstance.fm_save_id == save_id)
        )
        or 0
    )
    verified_dates = int(
        session.scalar(
            select(func.count())
            .select_from(PlayerInstance)
            .join(PlayerSnapshot, PlayerSnapshot.id == PlayerInstance.latest_snapshot_id)
            .where(
                PlayerInstance.fm_save_id == save_id,
                PlayerSnapshot.game_date_status == "verified",
            )
        )
        or 0
    )
    clauses = int(
        session.scalar(
            select(func.count())
            .select_from(TransferClause)
            .join(Transfer, Transfer.id == TransferClause.transfer_id)
            .where(Transfer.fm_save_id == save_id)
        )
        or 0
    )
    installments = int(
        session.scalar(
            select(func.count())
            .select_from(TransferPaymentInstallment)
            .join(Transfer, Transfer.id == TransferPaymentInstallment.transfer_id)
            .where(Transfer.fm_save_id == save_id)
        )
        or 0
    )
    loans = int(
        session.scalar(
            select(func.count()).select_from(LoanRecord).where(LoanRecord.fm_save_id == save_id)
        )
        or 0
    )
    latest_job = session.scalar(
        select(ImportJob)
        .where(ImportJob.fm_save_id == save_id)
        .order_by(ImportJob.received_at.desc())
        .limit(1)
    )
    source_name = latest_job.source if latest_job is not None else "—"
    source_version = " / ".join(
        value for value in (latest_job.reader_version if latest_job else None, latest_job.game_build if latest_job else None) if value
    ) or None
    observed = session.scalar(
        select(func.max(PlayerSnapshot.observed_at))
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(PlayerInstance.fm_save_id == save_id)
    )
    observed_date = observed.date().isoformat() if observed else None
    updated_at = iso(observed) if observed else None

    # Source-confirmed requires: real source, a verified game date, and a structurally valid value.
    source_ok = latest_job is not None and latest_job.source in REAL_SOURCES
    date_ratio = verified_dates / latest_total if latest_total else 0.0
    ca_valid = max(ca_count - ca_invalid - ca_pa_invalid, 0)
    pa_valid = max(pa_count - pa_invalid - ca_pa_invalid, 0)
    ca_pa_valid = min(ca_valid, pa_valid)
    ca_pa_confirmed = ca_pa_valid if source_ok and date_ratio >= 0.95 else 0
    # UID conflicts make a player's identity ambiguous; exclude them from AI-eligible counts.
    uid_conflicted_latest = min(uid["duplicate_uid_rows"], latest_total)
    ca_pa_ai = max(ca_pa_confirmed - uid_conflicted_latest, 0)

    base_fields = [
        _field(
            "ca_pa",
            "CA / PA（当前能力 / 潜力）",
            status=_status(available=min(ca_count, pa_count), invalid=ca_invalid + pa_invalid + ca_pa_invalid,
                           total=latest_total),
            available=min(ca_count, pa_count),
            total=latest_total,
            valid=ca_pa_valid,
            source_confirmed=ca_pa_confirmed,
            cross_checked=0,
            ai_eligible=ca_pa_ai,
            source=source_name,
            source_version=source_version,
            observed_date=observed_date,
            updated_at=updated_at,
            scope="有快照球员",
            reason=(
                f"CA/PA 各 {ca_count}/{pa_count} 条；越界 {ca_invalid + pa_invalid} 条，CA>PA {ca_pa_invalid} 条；"
                f"来源与游戏日期可追溯，但当前没有第二来源交叉验证。"
            ),
        ),
        _field(
            "name",
            "球员姓名",
            status=_status(available=latest_total, invalid=0, total=latest_total),
            available=latest_total,
            total=latest_total,
            valid=latest_total,
            source_confirmed=latest_total if source_ok else 0,
            cross_checked=0,
            ai_eligible=latest_total if source_ok else 0,
            source=source_name,
            source_version=source_version,
            observed_date=observed_date,
            updated_at=updated_at,
            scope="有快照球员",
            reason="身份以存档内 UID 为准；中文名只使用游戏内真实名称，缺失保持 NULL。",
        ),
        _field(
            "market_value",
            "身价",
            status=_status(available=value_count, invalid=value_invalid, total=latest_total),
            available=value_count,
            total=latest_total,
            valid=max(value_count - value_invalid, 0),
            source_confirmed=max(value_count - value_invalid, 0) if source_ok else 0,
            cross_checked=0,
            ai_eligible=max(value_count - value_invalid, 0) if source_ok else 0,
            source=source_name,
            source_version=source_version,
            observed_date=observed_date,
            updated_at=updated_at,
            scope="有快照球员",
            reason=f"有值 {value_count}，缺失 {latest_total - value_count}；身价不是转会费，未知保持 NULL。",
        ),
        _field(
            "contract_end",
            "合同到期日",
            status=_status(available=contract_count, invalid=0, total=latest_total),
            available=contract_count,
            total=latest_total,
            valid=contract_count,
            source_confirmed=contract_count if source_ok else 0,
            cross_checked=0,
            ai_eligible=contract_count if source_ok else 0,
            source=source_name,
            source_version=source_version,
            observed_date=observed_date,
            updated_at=updated_at,
            scope="有快照球员",
            reason=f"有值 {contract_count}，缺失 {latest_total - contract_count}；缺失球员不参与到期风险排序。",
        ),
        _field(
            "contract_detail",
            "合同分字段明细（违约金/选项/工资结构）",
            status=_status(available=contract_detail_count, invalid=0, total=latest_total, not_read=contract_detail_count == 0),
            available=contract_detail_count,
            total=latest_total,
            valid=contract_detail_count,
            source_confirmed=contract_detail_count if source_ok else 0,
            cross_checked=0,
            ai_eligible=0,
            source=source_name,
            source_version=source_version,
            observed_date=observed_date,
            updated_at=updated_at,
            scope="有快照球员",
            reason="来源没有提供合同分字段块；只有到期日可读，细节不得推测。",
        ),
        _field(
            "age",
            "年龄",
            status=_status(available=age_count, invalid=0, total=latest_total),
            available=age_count,
            total=latest_total,
            valid=age_count,
            source_confirmed=age_count if source_ok else 0,
            cross_checked=0,
            ai_eligible=age_count if source_ok else 0,
            source=source_name,
            source_version=source_version,
            observed_date=observed_date,
            updated_at=updated_at,
            scope="有快照球员",
            reason="年龄来自来源或按游戏日期推导，不使用系统日期。",
        ),
        _field(
            "position",
            "位置与位置能力",
            status=_status(available=position_count, invalid=0, total=latest_total),
            available=position_count,
            total=latest_total,
            valid=position_count,
            source_confirmed=position_count if source_ok else 0,
            cross_checked=0,
            ai_eligible=position_count if source_ok else 0,
            source=source_name,
            source_version=source_version,
            observed_date=observed_date,
            updated_at=updated_at,
            scope="有快照球员",
            reason="位置代码与属性映射来自读取器；未映射代码不应猜测。",
        ),
        _field(
            "attributes",
            "属性明细",
            status=_status(available=attribute_players, invalid=0, total=latest_total),
            available=attribute_players,
            total=latest_total,
            valid=attribute_players,
            source_confirmed=attribute_players if source_ok else 0,
            cross_checked=0,
            ai_eligible=attribute_players if source_ok else 0,
            source=source_name,
            source_version=source_version,
            observed_date=observed_date,
            updated_at=updated_at,
            scope="有快照球员",
            reason="属性值按快照保存；缺失时不生成精确位置评分。",
        ),
        _field(
            "uid",
            "UID 唯一性",
            status=STATUS_PARTIAL if uid["conflicting_uid_groups"] else STATUS_VALID,
            available=uid["distinct_uids"],
            total=instance_total,
            valid=max(uid["distinct_uids"] - uid["conflicting_uid_groups"], 0),
            source_confirmed=uid["distinct_uids"] if source_ok else 0,
            cross_checked=0,
            ai_eligible=max(uid["distinct_uids"] - uid["conflicting_uid_groups"], 0) if source_ok else 0,
            source=source_name,
            source_version=source_version,
            observed_date=observed_date,
            updated_at=updated_at,
            scope="全部球员身份实例",
            reason=(
                f"不同 UID {uid['distinct_uids']}；重复 UID 组 {uid['duplicate_uid_groups']}，"
                f"其中 {uid['conflicting_uid_groups']} 组对应不同球员，需人工确认，不能合并。"
            ),
        ),
    ]

    club_field = _field(
        "club_link",
        "俱乐部归属",
        status=_status(available=club_count, invalid=dangling_club, total=latest_total),
        available=club_count,
        total=latest_total,
        valid=max(club_count - dangling_club, 0),
        source_confirmed=max(club_count - dangling_club, 0) if source_ok else 0,
        cross_checked=0,
        ai_eligible=max(club_count - dangling_club, 0) if source_ok else 0,
        source=source_name,
        source_version=source_version,
        observed_date=observed_date,
        updated_at=updated_at,
        scope="有快照球员",
        reason=(
            f"已解析 {club_count}，未解析 {latest_total - club_count}，悬空外键 {dangling_club}；"
            f"未解析不等于自由球员。另有 {transfer_only} 名仅转会引用球员没有快照。"
        ),
    )

    squad_rows = session.execute(
        select(SquadAssignment.squad_type, func.count())
        .where(SquadAssignment.fm_save_id == save_id)
        .group_by(SquadAssignment.squad_type)
    ).all()
    squad_counts = {str(name): int(count) for name, count in squad_rows}
    loan_rows = session.execute(
        select(SquadAssignment.loan_status, func.count())
        .where(SquadAssignment.fm_save_id == save_id)
        .group_by(SquadAssignment.loan_status)
    ).all()
    loan_counts = {str(name): int(count) for name, count in loan_rows}
    assigned_players = int(
        session.scalar(
            select(func.count(func.distinct(SquadAssignment.player_instance_id))).where(
                SquadAssignment.fm_save_id == save_id
            )
        )
        or 0
    )
    attribution_field = _field(
        "club_attribution",
        "阵容归属类型（一线队/预备队/青年队/外租）",
        status=_status(available=assigned_players, invalid=0, total=latest_total),
        available=assigned_players,
        total=latest_total,
        valid=assigned_players,
        source_confirmed=assigned_players if source_ok else 0,
        cross_checked=0,
        ai_eligible=assigned_players if source_ok else 0,
        source="阵容声明导入",
        source_version=source_version,
        observed_date=observed_date,
        updated_at=updated_at,
        scope="有快照球员",
        reason=(
            f"一线队 {squad_counts.get('senior', 0)} / 预备队 {squad_counts.get('reserve', 0)} / "
            f"青年队 {squad_counts.get('youth', 0)}；外租标记 {loan_counts.get('loaned_in', 0)}（与梯队可重叠）。"
            f"无阵容声明 {latest_total - assigned_players} 人；未解析俱乐部 {latest_total - club_count} 人，"
            "不得当作自由球员或已离队。"
        ),
    )

    history_field = _field(
        "multi_date_history",
        "多日期历史观察（≥2 个 game_date）",
        status=_status(available=history["players_with_two_dates"], invalid=0, total=latest_total),
        available=history["players_with_two_dates"],
        total=latest_total,
        valid=history["players_with_two_dates"],
        source_confirmed=history["players_with_two_dates"] if source_ok else 0,
        cross_checked=0,
        ai_eligible=history["players_with_two_dates"] if source_ok else 0,
        source="多次扫描累计",
        source_version=source_version,
        observed_date=observed_date,
        updated_at=updated_at,
        scope="有快照球员",
        reason=(
            f"不同 game_date {history['distinct_game_dates']} 个；"
            f"满足 ≥2 个日期的球员 {history['players_with_two_dates']} 人。"
            "不足时显示「历史观察不足，暂无法计算成长趋势」，不生成虚假成长榜。"
        ),
    )

    unsupported_stats = source_name in STATISTICS_UNSUPPORTED_SOURCES
    match_fields = []
    for key, label in (
        ("appearances", "出场 / 首发"),
        ("minutes", "上场时间"),
        ("goals_assists", "进球 / 助攻"),
        ("cards_rating", "黄牌 / 红牌 / 平均评分"),
    ):
        match_fields.append(
            _field(
                key,
                label,
                status=STATUS_NOT_READ,
                available=0,
                total=latest_total,
                valid=0,
                source_confirmed=0,
                cross_checked=0,
                ai_eligible=0,
                source=source_name,
                source_version=source_version,
                observed_date=observed_date,
                updated_at=updated_at,
                scope="有快照球员",
                reason=(
                    ("当前适配器明确声明不提供赛季统计块；" if unsupported_stats else "读取器没有上报赛季统计块；")
                    + f"player_statistics={statistics_rows}，快照出场字段={appearance_count}，时间字段={minutes_count}。"
                    + "不得用 0 或示例数据代替。"
                ),
            )
        )

    transfer_fields = [
        _field(
            "transfer_records",
            "转会记录状态",
            status=_status(available=transfer["completed"] + transfer["pending"] + transfer["agreed"],
                           invalid=0, total=transfer["total"]),
            available=transfer["completed"] + transfer["pending"] + transfer["agreed"],
            total=transfer["total"],
            valid=transfer["completed"] + transfer["pending"] + transfer["agreed"],
            source_confirmed=transfer["completed"] + transfer["pending"] + transfer["agreed"],
            cross_checked=0,
            ai_eligible=transfer["completed"],
            source="转会历史导入",
            source_version=source_version,
            observed_date=observed_date,
            updated_at=updated_at,
            scope="当前存档全部转会记录",
            reason=(
                f"completed {transfer['completed']} / pending {transfer['pending']} / agreed {transfer['agreed']}；"
                "agreed 与 pending 不得当作已完成成交。"
            ),
        ),
        _field(
            "transfer_fee",
            "转会费用",
            status=_status(available=transfer["completed_fee_known"], invalid=0, total=transfer["completed"]),
            available=transfer["completed_fee_known"],
            total=transfer["completed"],
            valid=transfer["completed_fee_known"],
            source_confirmed=transfer["learning_eligible"],
            cross_checked=0,
            ai_eligible=transfer["learning_eligible"],
            source="转会历史导入 + V6.5 费用取证",
            source_version=source_version,
            observed_date=observed_date,
            updated_at=updated_at,
            scope="completed 转会",
            reason=(
                f"已知费用 {transfer['completed_fee_known']}，未知 {transfer['completed_fee_unknown']}；"
                "未知金额保持 NULL，不设为 0；身价不是转会费。"
            ),
        ),
        _field(
            "transfer_currency",
            "费用币种",
            status=_status(available=transfer["total"] - transfer["unknown_currency"], invalid=0, total=transfer["total"]),
            available=transfer["total"] - transfer["unknown_currency"],
            total=transfer["total"],
            valid=transfer["total"] - transfer["unknown_currency"],
            source_confirmed=0,
            cross_checked=0,
            ai_eligible=0,
            source="转会历史导入",
            source_version=source_version,
            observed_date=observed_date,
            updated_at=updated_at,
            scope="当前存档全部转会记录",
            reason=(
                f"币种未知 {transfer['unknown_currency']} 条；原始币种字段尚未保存，"
                "未确认币种时不得推断或换算成用户显示货币。"
            ),
        ),
        _field(
            "transfer_terms",
            "条款（分期/附加/租借/二转分成）",
            status=_status(available=transfer["terms_read"], invalid=0, total=transfer["total"], not_read=transfer["terms_read"] == 0),
            available=transfer["terms_read"],
            total=transfer["total"],
            valid=transfer["terms_read"],
            source_confirmed=transfer["terms_read"],
            cross_checked=0,
            ai_eligible=transfer["terms_read"],
            source="V6.5 条款取证",
            source_version=source_version,
            observed_date=observed_date,
            updated_at=updated_at,
            scope="当前存档全部转会记录",
            reason=(
                f"已读取/确认条款 {transfer['terms_read']} 条（其中确认无条款 {transfer['terms_confirmed_none']} 条），"
                f"条款表 {clauses} 条、分期 {installments} 条、租借 {loans} 条；"
                "NOT_STORED/UNKNOWN 不得显示为确定没有条款。"
            ),
        ),
    ]

    notes = [
        f"身份档案 {instance_total} 人，其中有快照 {latest_total} 人、仅转会引用 {transfer_only} 人；"
        "字段覆盖率以有快照球员为分母，身份数量以全部实例为分母，两者不得混用。",
        f"不同 game_date {history['distinct_game_dates']} 个；满足 ≥2 个日期的球员 {history['players_with_two_dates']} 人。",
        f"UID 冲突组 {uid['conflicting_uid_groups']} 个；这些球员的身份结论需要人工确认。",
        f"来源确认按最近导入批次 ({source_name}) 判定；混合来源存档需要逐快照复核。",
        "真实性交叉验证当前为 0：没有第二份独立来源，不能用结构校验冒充真实性验证。",
        "比赛统计来自不支持的适配器/读取器，统一标记 NOT_READ，不显示 0 条已检查。",
    ]

    return {
        "save_id": save_id,
        "generated_at": iso(datetime.now(timezone.utc)),
        "status_vocabulary": STATUS_VOCABULARY,
        "rate_definitions": RATE_DEFINITIONS,
        "denominators": {
            "player_instances": instance_total,
            "players_with_snapshot": latest_total,
            "players_without_snapshot": max(instance_total - latest_total, 0),
            "transfer_only_players": transfer_only,
            "latest_snapshot_players": latest_total,
            "distinct_game_dates": history["distinct_game_dates"],
            "players_with_two_dates": history["players_with_two_dates"],
            "statistics_rows": statistics_rows,
            "verified_game_dates": verified_dates,
            "latest_snapshot_rows": snapshot_count,
            "canonical_rows": history["canonical_rows"],
            "uid_observation_rows": history["uid_observation_rows"],
        },
        "uid": uid,
        "layers": [
            {"key": "base", "label": "基础球员数据", "fields": base_fields},
            {"key": "club", "label": "球队关系数据", "fields": [club_field, attribution_field]},
            {"key": "history", "label": "历史成长数据", "fields": [history_field]},
            {"key": "match", "label": "比赛表现数据", "fields": match_fields},
            {"key": "transfer", "label": "转会与合同数据", "fields": transfer_fields},
        ],
        "notes": notes,
    }
