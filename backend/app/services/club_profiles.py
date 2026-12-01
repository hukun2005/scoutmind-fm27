"""V4.4.2 俱乐部交易画像（买方 / 卖方 / 租借分开学习）。

所有结论必须来自真实、已完成且有来源的交易样本；预测与未验证交易不进入画像。
画像按存档隔离，并带时间衰减：越久远的样本权重越低（半衰期 2 年）。

输出只描述“历史倾向”，不能断言“一定接受某类条款”。
"""

from __future__ import annotations

import json
from datetime import date
from statistics import median
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..analytics.deals import NON_STAT_TYPES
from ..ingestion.attributes import position_group as position_group_of
from ..models import Club, PlayerInstance, Transfer, TransferClause

HALF_LIFE_YEARS = 2.0
_LOAN_TYPES = {"loan", "loan_with_option"}


def _decay_weight(transfer_date: date | None, anchor: date) -> float:
    if transfer_date is None:
        return 0.25
    days = max((anchor - transfer_date).days, 0)
    return round(0.5 ** (days / 365.25 / HALF_LIFE_YEARS), 4)


def _weighted_mean(values: list[tuple[float, float]]) -> float | None:
    total_weight = sum(weight for _, weight in values)
    if total_weight <= 0:
        return None
    return round(sum(value * weight for value, weight in values) / total_weight, 2)


def _confidence(sample: int) -> str:
    if sample >= 20:
        return "high"
    if sample >= 8:
        return "medium"
    if sample > 0:
        return "low"
    return "none"


def _loan_profile(transfers: list[Transfer], side: str) -> dict[str, Any]:
    loans = [row for row in transfers if (row.transfer_type or "").lower() in _LOAN_TYPES]
    fees = [float(row.loan_fee) for row in loans if row.loan_fee is not None]
    wages = [float(row.wage_contribution) for row in loans if row.wage_contribution is not None]
    return {
        "side": side,
        "loan_count": len(loans),
        "loan_share": round(len(loans) / len(transfers), 3) if transfers else None,
        "with_loan_fee": len(fees),
        "median_loan_fee": round(median(fees), 2) if fees else None,
        "with_wage_contribution": len(wages),
        "median_wage_contribution": round(median(wages), 2) if wages else None,
    }


def _side_profile(transfers: list[Transfer], clauses_by_transfer: dict[int, list[TransferClause]], anchor: date) -> dict[str, Any]:
    # 买方/卖方画像只统计永久转会；租借单独进入 loan_profile。
    transfers = [
        row for row in transfers
        if (row.transfer_type or "").lower() not in NON_STAT_TYPES
        and (row.transfer_type or "").lower() not in _LOAN_TYPES
    ]
    fees = [(float(row.effective_fee or row.base_fee), _decay_weight(row.transfer_date, anchor)) for row in transfers
            if (row.effective_fee or row.base_fee) is not None]
    ages = [int(row.player_age_at_transfer) for row in transfers if row.player_age_at_transfer is not None]
    positions: dict[str, int] = {}
    for row in transfers:
        group = position_group_of(getattr(row, "_position", None)) or "UNKNOWN"
        positions[group] = positions.get(group, 0) + 1
    clause_counter: dict[str, int] = {}
    for transfer in transfers:
        for clause in clauses_by_transfer.get(transfer.id, []):
            clause_counter[clause.clause_type] = clause_counter.get(clause.clause_type, 0) + 1
    total_clauses = sum(clause_counter.values())
    raw_fees = [float(row.effective_fee or row.base_fee) for row in transfers
                if (row.effective_fee or row.base_fee) is not None]
    return {
        "deals": len(transfers),
        "priced_deals": len(fees),
        "weighted_mean_fee": _weighted_mean(fees),
        "median_fee": round(median(raw_fees), 2) if raw_fees else None,
        "min_fee": round(min(raw_fees), 2) if raw_fees else None,
        "max_fee": round(max(raw_fees), 2) if raw_fees else None,
        "median_age": round(median(ages), 1) if ages else None,
        "position_mix": positions,
        "clause_mix": {
            key: {"count": count, "share": round(count / total_clauses, 3)}
            for key, count in sorted(clause_counter.items())
        } if total_clauses else {},
        "installment_tendency": (
            round(clause_counter.get("INSTALLMENT", 0) / total_clauses, 3) if total_clauses else None
        ),
        "addon_tendency": round(clause_counter.get("ADDON", 0) / total_clauses, 3) if total_clauses else None,
        "sell_on_tendency": (
            round(clause_counter.get("SELL_ON_PERCENTAGE", 0) / total_clauses, 3) if total_clauses else None
        ),
        "currency_mix": _currency_mix(raw_fees, transfers),
    }


def _currency_mix(fees: list[float], transfers: list[Transfer]) -> dict[str, int]:
    mix: dict[str, int] = {}
    for row in transfers:
        if row.effective_fee is None and row.base_fee is None:
            continue
        currency = row.currency or "EUR"
        mix[currency] = mix.get(currency, 0) + 1
    return mix


def rebuild_profiles(session: Session, save_id: int, *, club_ids: list[int] | None = None) -> dict[str, Any]:
    """重建指定（默认全部）俱乐部的买卖租画像。"""
    stmt = select(Transfer).where(
        Transfer.fm_save_id == save_id,
        Transfer.status == "completed",
        Transfer.transfer_type != "synthetic",
    )
    if club_ids:
        stmt = stmt.where(
            (Transfer.from_club_id.in_(club_ids)) | (Transfer.to_club_id.in_(club_ids))
        )
    transfers = session.scalars(stmt).all()
    if not transfers:
        return {"clubs": 0, "transfers": 0, "note": "没有可用于画像的真实已完成交易"}

    anchor_candidates = [row.transfer_date for row in transfers if row.transfer_date]
    anchor = max(anchor_candidates) if anchor_candidates else date.today()

    # 位置来自球员实例；一次查询避免逐行 N+1。
    instance_ids = [row.player_instance_id for row in transfers if row.player_instance_id]
    positions = {
        row.id: row.position
        for row in session.scalars(select(PlayerInstance).where(PlayerInstance.id.in_(instance_ids or [-1])))
    }
    clauses: list[TransferClause] = session.scalars(
        select(TransferClause).where(
            TransferClause.fm_save_id == save_id,
            TransferClause.transfer_id.in_([row.id for row in transfers]),
        )
    ).all()
    clauses_by_transfer: dict[int, list[TransferClause]] = {}
    for clause in clauses:
        if clause.transfer_id is not None:
            clauses_by_transfer.setdefault(clause.transfer_id, []).append(clause)

    by_buyer: dict[int, list[Transfer]] = {}
    by_seller: dict[int, list[Transfer]] = {}
    for row in transfers:
        row._position = positions.get(row.player_instance_id)  # type: ignore[attr-defined]
        if row.to_club_id is not None:
            by_buyer.setdefault(row.to_club_id, []).append(row)
        if row.from_club_id is not None:
            by_seller.setdefault(row.from_club_id, []).append(row)

    all_club_ids = set(by_buyer) | set(by_seller)
    updated = 0
    for club_id in all_club_ids:
        buys = by_buyer.get(club_id, [])
        sells = by_seller.get(club_id, [])
        sample = len(buys) + len(sells)
        stats = {
            "club_id": club_id,
            "club_name": session.scalar(select(Club.name).where(Club.id == club_id)),
            "sample_size": sample,
            "anchor_date": anchor.isoformat(),
            "half_life_years": HALF_LIFE_YEARS,
            "buyer_profile": _side_profile(buys, clauses_by_transfer, anchor),
            "seller_profile": _side_profile(sells, clauses_by_transfer, anchor),
            "loan_buyer_profile": _loan_profile(buys, "buyer"),
            "loan_seller_profile": _loan_profile(sells, "seller"),
        }
        confidence = {
            "sample": sample,
            "buyer": _confidence(len(buys)),
            "seller": _confidence(len(sells)),
            "overall": _confidence(sample),
            "note": "样本不足时只描述已知倾向，不能推断一定会接受某类条款。",
        }
        from ..models import ClubTransferProfile  # 局部导入避免循环

        profile = session.scalar(
            select(ClubTransferProfile).where(
                ClubTransferProfile.fm_save_id == save_id,
                ClubTransferProfile.club_id == club_id,
            )
        )
        if profile is None:
            profile = ClubTransferProfile(fm_save_id=save_id, club_id=club_id)
            session.add(profile)
        profile.sample_size = sample
        profile.stats_json = json.dumps(stats, ensure_ascii=False, sort_keys=True)
        profile.confidence_json = json.dumps(confidence, ensure_ascii=False, sort_keys=True)
        updated += 1

    session.commit()
    return {"clubs": updated, "transfers": len(transfers), "anchor_date": anchor.isoformat()}


def get_profile(session: Session, save_id: int, club_id: int) -> dict[str, Any]:
    from ..models import ClubTransferProfile

    profile = session.scalar(
        select(ClubTransferProfile).where(
            ClubTransferProfile.fm_save_id == save_id,
            ClubTransferProfile.club_id == club_id,
        )
    )
    if profile is None:
        return {
            "club_id": club_id,
            "sample_size": 0,
            "status": "NOT_BUILT",
            "confidence": "none",
            "note": "尚未生成画像；请先运行市场学习或画像重建。",
        }
    try:
        stats = json.loads(profile.stats_json or "{}")
    except json.JSONDecodeError:
        stats = {}
    try:
        confidence = json.loads(profile.confidence_json or "{}")
    except json.JSONDecodeError:
        confidence = {}
    stats["status"] = "OK" if profile.sample_size else "INSUFFICIENT_SAMPLE"
    stats["confidence_detail"] = confidence
    return stats
