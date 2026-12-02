"""FM27 存档货币识别：只依据可追溯证据，不默认 EUR/USD。

证据优先级（权重）：

1. ``transfer_history.currency`` / ``currency_original``：真实导入交易的币种字段；
2. ``recruitment_budget_snapshots.currency``：用户/真实读取的预算币种；
3. ``transfer_clauses.currency``：结构化条款币种；
4. 原始记录中的货币符号/代码：**只作参考，不能单独作为识别依据**。

输出状态：

* ``CONFIRMED``：单一币种且样本充分、占比 >= 90%；
* ``DETECTED``：多数币种（>= 60%）但样本或纯度不足；
* ``CONFLICT``：多个币种均占显著比例，无法确定单一存档币种；
* ``UNKNOWN``：没有强证据（仅有符号 / 无数据）。

识别结果写入 ``save_currency_profiles``，每次检测覆盖证据但保留检测时间。
"""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import (
    RawDealRecord,
    RecruitmentBudgetSnapshot,
    SaveCurrencyProfile,
    Transfer,
    TransferClause,
)
from ...utils import iso, utcnow
from .constants import (
    SAVE_CURRENCY_CONFIRMED,
    SAVE_CURRENCY_CONFLICT,
    SAVE_CURRENCY_DETECTED,
    SAVE_CURRENCY_UNKNOWN,
    normalize_currency,
)

#: 从原始记录中提取币种符号/代码（仅作辅助证据）。
_SYMBOL_PATTERN = re.compile(r"([£€$¥￥₩])|(?<![A-Za-z])(EUR|GBP|USD|CNY|JPY|KRW|BRL|ARS|TRY)(?![A-Za-z])")
_SYMBOLS = {"£": "GBP", "€": "EUR", "$": "USD", "¥": "CNY", "￥": "CNY", "₩": "KRW"}

#: 权重：符号证据不参与判定，只记录。
WEIGHT_STRONG = 1.0
WEIGHT_RAW = 0.5


def _add(votes: Counter[str], sources: dict[str, dict[str, Any]], code: str | None, weight: float, source: str, count: int) -> None:
    if not code or count <= 0:
        return
    votes[code] += weight * count
    entry = sources.setdefault(code, {"count": 0, "sources": {}, "weighted": 0.0})
    entry["count"] += count
    entry["weighted"] = round(entry["weighted"] + weight * count, 2)
    entry["sources"][source] = int(entry["sources"].get(source, 0)) + count


def _raw_currency_votes(db: Session, save_id: int, limit: int = 500) -> Counter[str]:
    votes: Counter[str] = Counter()
    rows = db.scalars(
        select(RawDealRecord.raw_json)
        .where(RawDealRecord.fm_save_id == save_id)
        .order_by(RawDealRecord.id.desc())
        .limit(limit)
    )
    for raw in rows:
        for match in _SYMBOL_PATTERN.finditer(raw or ""):
            symbol, code = match.groups()
            votes[_SYMBOLS.get(symbol, code) if symbol else code] += 1
    return votes


def collect_evidence(db: Session, save_id: int) -> dict[str, Any]:
    """收集所有可追溯证据；不读写识别结果。"""
    votes: Counter[str] = Counter()
    sources: dict[str, dict[str, Any]] = {}
    strong_votes = 0
    samples: list[dict[str, Any]] = []

    transfer_currencies = Counter(
        row[0]
        for row in db.execute(
            select(Transfer.currency).where(
                Transfer.fm_save_id == save_id, Transfer.currency.is_not(None)
            )
        )
        if normalize_currency(row[0])
    )
    for code, count in transfer_currencies.items():
        normalize = normalize_currency(code)
        _add(votes, sources, normalize, WEIGHT_STRONG, "transfer.currency", count)
        strong_votes += count

    original_currencies = Counter(
        row[0]
        for row in db.execute(
            select(Transfer.currency_original).where(
                Transfer.fm_save_id == save_id, Transfer.currency_original.is_not(None)
            )
        )
        if normalize_currency(row[0])
    )
    for code, count in original_currencies.items():
        _add(votes, sources, normalize_currency(code), WEIGHT_STRONG, "transfer.currency_original", count)
        strong_votes += count

    budget_currencies = Counter(
        row[0]
        for row in db.execute(
            select(RecruitmentBudgetSnapshot.currency).where(
                RecruitmentBudgetSnapshot.fm_save_id == save_id,
                RecruitmentBudgetSnapshot.is_user_input.is_(True),
            )
        )
        if normalize_currency(row[0])
    )
    for code, count in budget_currencies.items():
        _add(votes, sources, normalize_currency(code), WEIGHT_STRONG, "budget_snapshot.currency", count)
        strong_votes += count

    clause_currencies = Counter(
        row[0]
        for row in db.execute(
            select(TransferClause.currency).where(
                TransferClause.fm_save_id == save_id, TransferClause.currency.is_not(None)
            )
        )
        if normalize_currency(row[0])
    )
    for code, count in clause_currencies.items():
        _add(votes, sources, normalize_currency(code), WEIGHT_STRONG * 0.8, "transfer_clause.currency", count)
        strong_votes += count

    raw_votes = _raw_currency_votes(db, save_id)
    for code, count in raw_votes.items():
        _add(votes, sources, code, WEIGHT_RAW, "raw_record.symbol", count)

    recent = db.execute(
        select(Transfer.id, Transfer.currency, Transfer.transfer_date, Transfer.player_name)
        .where(Transfer.fm_save_id == save_id)
        .order_by(Transfer.transfer_date.desc(), Transfer.id.desc())
        .limit(5)
    ).all()
    for row in recent:
        samples.append(
            {
                "transfer_id": int(row[0]),
                "currency": row[1],
                "transfer_date": iso(row[2]),
                "player_name": row[3],
            }
        )

    return {
        "votes": dict(votes),
        "sources": sources,
        "strong_votes": strong_votes,
        "raw_only_votes": sum(raw_votes.values()),
        "samples": samples,
        "transfer_currencies": dict(transfer_currencies),
        "original_currencies": dict(original_currencies),
        "budget_currencies": dict(budget_currencies),
        "clause_currencies": dict(clause_currencies),
    }


def decide(evidence: dict[str, Any]) -> dict[str, Any]:
    """根据证据给出状态、币种与置信度；符号证据不能单独决定。"""
    strong = int(evidence.get("strong_votes") or 0)
    votes: dict[str, float] = {
        str(code): float(value)
        for code, value in (evidence.get("votes") or {}).items()
        if code
    }
    strong_votes: dict[str, float] = {}
    for code, info in (evidence.get("sources") or {}).items():
        weighted = 0.0
        for source, count in (info.get("sources") or {}).items():
            if source == "raw_record.symbol":
                continue
            weight = WEIGHT_STRONG if source != "transfer_clause.currency" else WEIGHT_STRONG * 0.8
            weighted += weight * int(count)
        if weighted > 0:
            strong_votes[code] = weighted

    if not strong_votes or strong <= 0:
        reason = (
            "只有货币符号证据，符号不能作为唯一识别依据"
            if evidence.get("raw_only_votes")
            else "存档中没有可用的币种字段"
        )
        return {
            "currency": None,
            "status": SAVE_CURRENCY_UNKNOWN,
            "confidence": 0.0,
            "reason": reason,
            "shares": {},
            "symbol_evidence_only": bool(evidence.get("raw_only_votes")),
        }

    total = sum(strong_votes.values())
    ranking = sorted(strong_votes.items(), key=lambda item: item[1], reverse=True)
    top_code, top_weight = ranking[0]
    top_share = top_weight / total if total else 0.0
    shares = {code: round(weight / total, 4) for code, weight in ranking}
    significant = [code for code, weight in ranking if weight / total >= 0.2]

    if len(significant) > 1 and top_share < 0.8:
        return {
            "currency": None,
            "status": SAVE_CURRENCY_CONFLICT,
            "confidence": round(top_share, 4),
            "reason": "多个币种均占显著比例，无法确定单一存档币种",
            "shares": shares,
        }
    if top_share >= 0.9 and strong >= 3:
        status = SAVE_CURRENCY_CONFIRMED
        reason = "单一币种且样本充分"
    else:
        status = SAVE_CURRENCY_DETECTED
        reason = "多数字段一致，但样本或纯度不足，仅作识别结果"
    confidence = round(min(1.0, top_share) * min(1.0, strong / 5.0), 4)
    return {
        "currency": top_code,
        "status": status,
        "confidence": confidence,
        "reason": reason,
        "shares": shares,
    }


def detect_save_currency(db: Session, save_id: int, *, persist: bool = True) -> dict[str, Any]:
    """执行识别并（可选）写入 ``save_currency_profiles``。"""
    evidence = collect_evidence(db, save_id)
    decision = decide(evidence)
    payload = {
        "save_id": save_id,
        **decision,
        "evidence": evidence,
        "detected_at": iso(utcnow()),
        "rule": "币种字段优先；货币符号不能单独作为识别依据；未知保持 UNKNOWN",
    }
    if persist:
        profile = db.scalar(select(SaveCurrencyProfile).where(SaveCurrencyProfile.fm_save_id == save_id))
        if profile is None:
            profile = SaveCurrencyProfile(fm_save_id=save_id)
            db.add(profile)
        profile.currency = decision["currency"]
        profile.status = decision["status"]
        profile.confidence = decision["confidence"]
        profile.source = "detection"
        profile.evidence_json = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        profile.detected_at = utcnow()
        db.flush()
    return payload


def save_currency_profile(db: Session, save_id: int) -> dict[str, Any] | None:
    """读取已保存的识别结果；没有检测过返回 ``None``。"""
    profile = db.scalar(select(SaveCurrencyProfile).where(SaveCurrencyProfile.fm_save_id == save_id))
    if profile is None:
        return None
    try:
        evidence = json.loads(profile.evidence_json or "{}")
    except ValueError:
        evidence = {}
    return {
        "save_id": save_id,
        "currency": profile.currency,
        "status": profile.status,
        "confidence": profile.confidence,
        "detected_at": iso(profile.detected_at),
        "evidence": evidence.get("evidence", {}),
        "reason": evidence.get("reason"),
        "rule": evidence.get("rule"),
    }
