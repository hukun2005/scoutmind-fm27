"""V4.5.4 买方 / 卖方双向学习与俱乐部交易关系。

既有 ``transfer_learning`` 已按 buying/selling 两侧累计画像；本模块补齐三项任务书要求：

1. **双向画像**：同一俱乐部同时拥有买方画像与卖方画像，分别统计价格、年龄段、条款偏好；
2. **俱乐部关系**：买方 ↔ 卖方的历史交易数量、成交金额（按币种分开，汇率可用时才归一化）、
   谈判模式与常见条款组合；
3. **可信度分层**：VERIFIED / PARTIALLY_VERIFIED / UNVERIFIED / PREDICTED 严格分开，
   样本不足时返回 ``INSUFFICIENT_SAMPLE``，预测值永不进入真实统计。

金额规则：不同币种不直接相加；只有 ``currency_conversions`` 中有交易日期汇率的金额
才进入 ``normalized`` 汇总，否则保留 ``by_currency`` 原始分币种统计。
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import date
from typing import Any, Iterable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    Club,
    ClubTransferRelationship,
    CurrencyConversion,
    TransferClause,
    TransferLearningEvent,
)
from ..utils import iso, utcnow
from .currency import engine
from .currency.constants import (
    BASE_CURRENCY,
    TRUST_PARTIALLY_VERIFIED,
    TRUST_PREDICTED,
    TRUST_UNVERIFIED,
    TRUST_VERIFIED,
)
from . import transfer_strategy

MAX_LIST = 200
MAX_PLAYERS = 200
MIN_RELATIONSHIP_SAMPLE = 3


def _loads(raw: str | None) -> dict[str, Any]:
    try:
        value = json.loads(raw or "{}")
        return value if isinstance(value, dict) else {}
    except ValueError:
        return {}


def _dumps(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _trust_of(verification: str | None) -> str:
    value = (verification or "").upper()
    if value in {"VERIFIED", "CONFIRMED"}:
        return TRUST_VERIFIED
    if value in {"PARTIALLY_VERIFIED", "IMPORTED", "DERIVED"}:
        return TRUST_PARTIALLY_VERIFIED
    if value == "PREDICTED":
        return TRUST_PREDICTED
    return TRUST_UNVERIFIED


def normalize_event_amounts(db: Session, save_id: int, events: Iterable[TransferLearningEvent]) -> int:
    """为真实学习事件建立金额归一化记录（带交易日期汇率），返回记录数。"""
    count = 0
    for event in events:
        if event.amount is None or not event.currency:
            continue
        on_date = event.game_date or (event.observed_at.date() if event.observed_at else None)
        engine.record_normalization(
            db,
            save_id=save_id,
            scope_type="learning_event",
            scope_id=int(event.id),
            amount=event.amount,
            currency=event.currency,
            target_currency=BASE_CURRENCY,
            on_date=on_date,
            trust=_trust_of(event.verification_status),
            evidence={
                "source": event.source,
                "event_type": event.event_type,
                "verification_status": event.verification_status,
                "game_date": iso(on_date),
            },
        )
        count += 1
    return count


def _empty_side() -> dict[str, Any]:
    return {
        "deals": 0,
        "completed": 0,
        "loans": 0,
        "free": 0,
        "fee_total_by_currency": {},
        "fee_count_by_currency": {},
        "normalized_fee_total": 0.0,
        "normalized_fee_count": 0,
        "ages": {},
        "positions": {},
        "players": [],
        "negotiation": {"submitted": 0, "accepted": 0, "rejected": 0, "countered": 0},
        "options": 0,
        "obligations": 0,
        "first_event_at": None,
        "last_event_at": None,
    }


def _empty_relationship_stats() -> dict[str, Any]:
    return {
        "buyer": _empty_side(),
        "seller": _empty_side(),
        "currencies": [],
        "amount_missing": 0,
        "by_currency": {},
        "normalized_total": 0.0,
        "normalized_count": 0,
        "first_event_at": None,
        "last_event_at": None,
    }


def _merge_side(raw: dict[str, Any] | None) -> dict[str, Any]:
    base = _empty_side()
    if isinstance(raw, dict):
        for key, value in raw.items():
            if key in base and isinstance(base[key], dict) and isinstance(value, dict):
                base[key].update(value)
            elif key in base:
                base[key] = value
    return base


def _merge_stats(raw: dict[str, Any] | None) -> dict[str, Any]:
    base = _empty_relationship_stats()
    if not isinstance(raw, dict):
        return base
    base["buyer"] = _merge_side(raw.get("buyer"))
    base["seller"] = _merge_side(raw.get("seller"))
    for key in ("currencies",):
        if isinstance(raw.get(key), list):
            base[key] = list(raw[key])
    for key in ("by_currency",):
        if isinstance(raw.get(key), dict):
            base[key] = dict(raw[key])
    for key in ("amount_missing", "normalized_count"):
        base[key] = int(raw.get(key) or 0)
    base["normalized_total"] = float(raw.get("normalized_total") or 0.0)
    for key in ("first_event_at", "last_event_at"):
        base[key] = raw.get(key)
    return base


def _normalized_amounts(db: Session, event_ids: list[int]) -> dict[int, float]:
    if not event_ids:
        return {}
    rows = db.scalars(
        select(CurrencyConversion).where(
            CurrencyConversion.scope_type == "learning_event",
            CurrencyConversion.scope_id.in_(event_ids),
        )
    )
    return {
        int(row.scope_id): float(row.converted_amount)
        for row in rows
        if row.converted_amount is not None
    }


def _apply(
    stats: dict[str, Any],
    side: dict[str, Any],
    event: TransferLearningEvent,
    normalized: float | None,
    *,
    relationship_level: bool = True,
) -> None:
    evidence = _loads(event.evidence_json)
    side["deals"] += 1
    if event.event_type == "TRANSFER_COMPLETED":
        if event.transaction_type == "free":
            side["free"] += 1
        else:
            side["completed"] += 1
    elif event.event_type == "LOAN_COMPLETED":
        side["loans"] += 1
    elif event.event_type == "LOAN_OPTION_RECORDED":
        side["options"] += 1
    elif event.event_type == "LOAN_OBLIGATION_RECORDED":
        side["obligations"] += 1
    elif event.event_type in {"OFFER_SUBMITTED", "OFFER_ACCEPTED", "OFFER_REJECTED", "COUNTER_OFFER_RECEIVED"}:
        key = {
            "OFFER_SUBMITTED": "submitted",
            "OFFER_ACCEPTED": "accepted",
            "OFFER_REJECTED": "rejected",
            "COUNTER_OFFER_RECEIVED": "countered",
        }[event.event_type]
        side["negotiation"][key] += 1

    if event.amount is None:
        if relationship_level:
            stats["amount_missing"] += 1
    else:
        currency = (event.currency or "UNKNOWN").upper()
        totals = side["fee_total_by_currency"]
        totals[currency] = round(float(totals.get(currency, 0.0)) + float(event.amount), 2)
        counts = side["fee_count_by_currency"]
        counts[currency] = int(counts.get(currency, 0)) + 1
        if relationship_level:
            stats["by_currency"][currency] = stats["by_currency"].get(currency, 0) + 1
        if currency not in stats["currencies"]:
            stats["currencies"].append(currency)
            if len(stats["currencies"]) > 12:
                del stats["currencies"][0: len(stats["currencies"]) - 12]
        if normalized is not None:
            side["normalized_fee_total"] = round(float(side["normalized_fee_total"]) + normalized, 2)
            side["normalized_fee_count"] += 1
            if relationship_level:
                stats["normalized_total"] = round(float(stats["normalized_total"]) + normalized, 2)
                stats["normalized_count"] += 1

    age = evidence.get("age")
    if age is not None:
        key = str(int(age))
        side["ages"][key] = int(side["ages"].get(key, 0)) + 1
    position = evidence.get("position")
    if position:
        key = str(position)[:16]
        side["positions"][key] = int(side["positions"].get(key, 0)) + 1
    identity = event.player_identity
    if identity and identity not in side["players"]:
        side["players"].append(identity)
        if len(side["players"]) > MAX_PLAYERS:
            del side["players"][0: len(side["players"]) - MAX_PLAYERS]
    stamp = iso(event.observed_at)
    if stamp:
        if not side["first_event_at"] or stamp < side["first_event_at"]:
            side["first_event_at"] = stamp
        if not side["last_event_at"] or stamp > side["last_event_at"]:
            side["last_event_at"] = stamp
        if not stats["first_event_at"] or stamp < stats["first_event_at"]:
            stats["first_event_at"] = stamp
        if not stats["last_event_at"] or stamp > stats["last_event_at"]:
            stats["last_event_at"] = stamp


def _credibility(sample: int, trust_counts: Counter[str], *, predicted: int = 0) -> dict[str, Any]:
    tier = transfer_strategy.confidence_tier(sample)
    observed = max(0, sample - predicted)
    if observed == 0:
        level = TRUST_UNVERIFIED
        label = "暂无真实样本"
    elif trust_counts[TRUST_VERIFIED] >= max(3, int(observed * 0.8)):
        level = TRUST_VERIFIED
        label = "真实成交验证充分"
    elif trust_counts[TRUST_VERIFIED] + trust_counts[TRUST_PARTIALLY_VERIFIED] >= int(observed * 0.5):
        level = TRUST_PARTIALLY_VERIFIED
        label = "部分验证，结论仅作参考"
    else:
        level = TRUST_UNVERIFIED
        label = "未验证数据，不生成确定性结论"
    verdict = "OK" if observed >= MIN_RELATIONSHIP_SAMPLE else "INSUFFICIENT_SAMPLE"
    return {
        "level": level,
        "label": label,
        "sample_size": sample,
        "observed_sample_size": observed,
        "predicted_samples": predicted,
        "verdict": verdict,
        "tier": tier,
        "verification_counts": dict(trust_counts),
    }


def update_relationships(
    db: Session, save_id: int, events: Iterable[TransferLearningEvent], user_club_id: int | None
) -> int:
    """把新事件增量写入俱乐部关系画像；返回更新行数。"""
    relevant = [
        event
        for event in events
        if event.buying_club_id is not None
        and event.selling_club_id is not None
        and event.event_type
        in {
            "TRANSFER_COMPLETED",
            "LOAN_COMPLETED",
            "LOAN_OPTION_RECORDED",
            "LOAN_OBLIGATION_RECORDED",
            "OFFER_SUBMITTED",
            "OFFER_ACCEPTED",
            "OFFER_REJECTED",
            "COUNTER_OFFER_RECEIVED",
        }
    ]
    if not relevant:
        return 0
    pairs = {(int(event.buying_club_id), int(event.selling_club_id)) for event in relevant}
    existing_rows: dict[tuple[int, int], ClubTransferRelationship] = {}
    for buyer, seller in pairs:
        row = db.scalar(
            select(ClubTransferRelationship).where(
                ClubTransferRelationship.fm_save_id == save_id,
                ClubTransferRelationship.buyer_club_id == buyer,
                ClubTransferRelationship.seller_club_id == seller,
            )
        )
        if row is None:
            row = ClubTransferRelationship(
                fm_save_id=save_id,
                buyer_club_id=buyer,
                seller_club_id=seller,
                last_event_id=0,
                sample_size=0,
                stats_json=_dumps(_empty_relationship_stats()),
                confidence_json=_dumps({}),
            )
            db.add(row)
        existing_rows[(buyer, seller)] = row
    db.flush()

    normalized_map = _normalized_amounts(db, [int(event.id) for event in relevant])
    # 置信度计数必须跨批次累计，否则后一次学习会覆盖前一次的真实验证比例。
    trust_counts: dict[tuple[int, int], Counter[str]] = {
        key: _trust_counter(_loads(row.confidence_json)) for key, row in existing_rows.items()
    }
    cached = {key: _merge_stats(_loads(row.stats_json)) for key, row in existing_rows.items()}
    updated = 0
    for event in sorted(relevant, key=lambda row: row.id):
        key = (int(event.buying_club_id), int(event.selling_club_id))
        row = existing_rows[key]
        if int(event.id) <= int(row.last_event_id or 0):
            continue
        stats = cached[key]
        normalized = normalized_map.get(int(event.id))
        _apply(stats, stats["buyer"], event, normalized, relationship_level=True)
        _apply(stats, stats["seller"], event, normalized, relationship_level=False)
        row.last_event_id = int(event.id)
        trust_counts[key][_trust_of(event.verification_status)] += 1
        updated += 1

    for key, row in existing_rows.items():
        stats = cached[key]
        row.stats_json = _dumps(stats)
        row.sample_size = int(stats["buyer"]["deals"])
        row.confidence_json = _dumps(_credibility(row.sample_size, trust_counts[key]))
    db.add_all(list(existing_rows.values()))
    db.commit()
    return updated


def _side_payload(side: dict[str, Any], *, sample: int, trust_counts: Counter[str]) -> dict[str, Any]:
    """买方/卖方画像通用视图：金额按币种分开，平均值只在同币种内计算。"""
    counts = side.get("fee_count_by_currency") or {}
    averages = {
        currency: round(total / max(1, int(counts.get(currency, 0))), 2)
        for currency, total in (side.get("fee_total_by_currency") or {}).items()
        if counts.get(currency)
    }
    return {
        "sample_size": sample,
        "completed": side.get("completed", 0),
        "loans": side.get("loans", 0),
        "free": side.get("free", 0),
        "fee_total_by_currency": side.get("fee_total_by_currency", {}),
        "fee_average_by_currency": averages,
        "normalized_fee_total": side.get("normalized_fee_total", 0.0),
        "normalized_fee_count": side.get("normalized_fee_count", 0),
        "ages": side.get("ages", {}),
        "positions": side.get("positions", {}),
        "negotiation": side.get("negotiation", {}),
        "options": side.get("options", 0),
        "obligations": side.get("obligations", 0),
        "first_event_at": side.get("first_event_at"),
        "last_event_at": side.get("last_event_at"),
        "credibility": _credibility(sample, trust_counts),
    }


def relationship_payload(
    db: Session, row: ClubTransferRelationship, *, club_names: dict[int, str] | None = None
) -> dict[str, Any]:
    stats = _merge_stats(_loads(row.stats_json))
    get_name = (club_names or {}).get
    confidence = _loads(row.confidence_json)
    return {
        "buyer_club_id": row.buyer_club_id,
        "buyer_club_name": get_name(row.buyer_club_id),
        "seller_club_id": row.seller_club_id,
        "seller_club_name": get_name(row.seller_club_id),
        "sample_size": row.sample_size,
        "buyer": _side_payload(stats["buyer"], sample=row.sample_size, trust_counts=_trust_counter(confidence)),
        "seller": _side_payload(stats["seller"], sample=row.sample_size, trust_counts=_trust_counter(confidence)),
        "currencies": stats["currencies"],
        "by_currency": stats["by_currency"],
        "normalized_total": stats["normalized_total"],
        "normalized_count": stats["normalized_count"],
        "amount_missing": stats["amount_missing"],
        "first_event_at": stats["first_event_at"],
        "last_event_at": stats["last_event_at"],
        "confidence": confidence,
    }


def _trust_counter(confidence: dict[str, Any]) -> Counter[str]:
    counts = confidence.get("verification_counts")
    if isinstance(counts, dict):
        return Counter({str(key): int(value) for key, value in counts.items()})
    return Counter()


def list_relationships(
    db: Session, save_id: int, *, club_id: int | None = None, limit: int = 50, offset: int = 0
) -> dict[str, Any]:
    stmt = select(ClubTransferRelationship).where(ClubTransferRelationship.fm_save_id == save_id)
    if club_id is not None:
        stmt = stmt.where(
            (ClubTransferRelationship.buyer_club_id == club_id)
            | (ClubTransferRelationship.seller_club_id == club_id)
        )
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = db.scalars(
        stmt.order_by(ClubTransferRelationship.sample_size.desc(), ClubTransferRelationship.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    names = {
        int(row.id): row.name
        for row in db.scalars(select(Club).where(Club.fm_save_id == save_id))
    }
    return {
        "items": [relationship_payload(db, row, club_names=names) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
        "min_sample": MIN_RELATIONSHIP_SAMPLE,
    }


def profile_blocks(db: Session, save_id: int, club_id: int) -> dict[str, Any]:
    """单个俱乐部的双向画像 + 主要交易伙伴 + 条款偏好（读时计算，不改历史）。"""
    rows = db.scalars(
        select(ClubTransferRelationship)
        .where(
            ClubTransferRelationship.fm_save_id == save_id,
            (ClubTransferRelationship.buyer_club_id == club_id)
            | (ClubTransferRelationship.seller_club_id == club_id),
        )
        .order_by(ClubTransferRelationship.sample_size.desc())
        .limit(10)
    ).all()
    names = {
        int(row.id): row.name
        for row in db.scalars(select(Club).where(Club.fm_save_id == save_id))
    }
    buyers: list[dict[str, Any]] = []
    sellers: list[dict[str, Any]] = []
    for row in rows:
        payload = relationship_payload(db, row, club_names=names)
        if row.buyer_club_id == club_id:
            partner = {
                "club_id": row.seller_club_id,
                "club_name": names.get(row.seller_club_id),
                "deals": row.sample_size,
                "confidence": payload["confidence"],
            }
            buyers.append(partner)
        if row.seller_club_id == club_id:
            partner = {
                "club_id": row.buyer_club_id,
                "club_name": names.get(row.buyer_club_id),
                "deals": row.sample_size,
                "confidence": payload["confidence"],
            }
            sellers.append(partner)

    return {
        "club_id": club_id,
        "as_buyer": {"top_sellers": buyers},
        "as_seller": {"top_buyers": sellers},
        "clause_preferences": _clause_preference_shares(db, save_id, club_id),
        "clause_combinations": {
            "buyer": _clause_combinations(db, save_id, club_id, side="buyer"),
            "seller": _clause_combinations(db, save_id, club_id, side="seller"),
        },
        "note": (
            "买卖双方画像分别统计；样本不足返回 INSUFFICIENT_SAMPLE；"
            "预测数据永远不进入真实统计。"
        ),
    }


def _clause_combinations(
    db: Session, save_id: int, club_id: int, *, side: str
) -> dict[str, Any]:
    """同一笔交易里同时出现的条款组合（只统计真实条款记录）。"""
    from ..models import Transfer

    column = Transfer.to_club_id if side == "buyer" else Transfer.from_club_id
    transfer_ids = [
        int(value)
        for value in db.scalars(
            select(Transfer.id).where(Transfer.fm_save_id == save_id, column == club_id)
        )
    ]
    if not transfer_ids:
        return {"sample_size": 0, "status": "INSUFFICIENT_SAMPLE", "combinations": []}
    rows = db.scalars(
        select(TransferClause).where(
            TransferClause.fm_save_id == save_id,
            TransferClause.transfer_id.in_(transfer_ids),
        )
    )
    grouped: dict[int, set[str]] = {}
    for row in rows:
        if row.transfer_id is None:
            continue
        grouped.setdefault(int(row.transfer_id), set()).add(str(row.clause_type))
    counter = Counter("+".join(sorted(types)) for types in grouped.values() if types)
    combinations = [
        {"combination": key, "count": count, "share": round(count / max(1, len(grouped)), 3)}
        for key, count in counter.most_common(10)
    ]
    return {
        "sample_size": len(grouped),
        "status": "OK" if len(grouped) >= MIN_RELATIONSHIP_SAMPLE else "INSUFFICIENT_SAMPLE",
        "combinations": combinations,
        "note": "组合只来自真实条款记录；没有记录时不推断条款组合。",
    }


def _clause_preference_shares(db: Session, save_id: int, club_id: int) -> dict[str, Any]:
    from .transfer_clauses import club_clause_preferences

    return {
        "seller": club_clause_preferences(db, save_id, club_id, side="seller"),
        "buyer": club_clause_preferences(db, save_id, club_id, side="buyer"),
    }


__all__ = [
    "MIN_RELATIONSHIP_SAMPLE",
    "list_relationships",
    "normalize_event_amounts",
    "profile_blocks",
    "relationship_payload",
    "update_relationships",
]
