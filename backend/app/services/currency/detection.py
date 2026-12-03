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
    FmSave,
    RawDealRecord,
    RecruitmentBudgetSnapshot,
    SaveCurrencyProfile,
    Transfer,
    TransferClause,
)
from ...utils import iso, utcnow
from . import fm_preferences
from .constants import (
    SAVE_CURRENCY_CONFIRMED,
    SAVE_CURRENCY_CONFLICT,
    SAVE_CURRENCY_DETECTED,
    SAVE_CURRENCY_UNKNOWN,
    SUPPORTED_CURRENCIES,
    normalize_currency,
)

#: 用户显式声明存档货币时使用的来源标识（不是自动识别，但属于可追溯证据）。
SAVE_CURRENCY_SOURCE_USER = "user_declared"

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
        # 游戏内货币偏好（只读）：只有与存档构建匹配的 VERIFIED 校准才参与识别。
        "fm27_preferences": fm_preferences.read_currency_preference(
            game_build=db.scalar(select(FmSave.game_build).where(FmSave.id == save_id)),
            db=db,
        ).to_dict(),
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
        # 游戏内货币偏好只有在索引→ISO 映射被真实校准后才可作为识别依据。
        pref = evidence.get("fm27_preferences") or {}
        pref_iso = normalize_currency(pref.get("detected_iso"))
        if pref_iso in SUPPORTED_CURRENCIES:
            return {
                "currency": pref_iso,
                "status": SAVE_CURRENCY_DETECTED,
                "confidence": 0.9,
                "reason": "来源：FM27 游戏内货币偏好（已校准映射）",
                "shares": {pref_iso: 1.0},
                "symbol_evidence_only": False,
            }
        reason = (
            "只有货币符号证据，符号不能作为唯一识别依据"
            if evidence.get("raw_only_votes")
            else "存档中没有可用的币种字段"
        )
        if pref.get("available") and pref.get("mapping_status") == "UNRESOLVED":
            reason = (
                "已读取游戏内货币偏好索引，但索引→ISO 映射未校准；"
                "未知保持 UNKNOWN，不猜测币种"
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


def detect_save_currency(
    db: Session, save_id: int, *, persist: bool = True, preserve_user_declared: bool = True
) -> dict[str, Any]:
    """执行识别并（可选）写入 ``save_currency_profiles``。

    真实 FM27 存档没有币种字段，自动识别通常只能是 ``UNKNOWN``。若用户已显式声明，
    默认保留声明，避免一次后台识别把人工证据覆盖成 UNKNOWN；只有显式要求
    ``preserve_user_declared=False`` 才会用自动识别结果覆盖。
    """
    evidence = collect_evidence(db, save_id)
    decision = decide(evidence)
    if preserve_user_declared and persist:
        existing = db.scalar(
            select(SaveCurrencyProfile).where(SaveCurrencyProfile.fm_save_id == save_id)
        )
        if (
            existing is not None
            and existing.source == SAVE_CURRENCY_SOURCE_USER
            and decision["status"] == SAVE_CURRENCY_UNKNOWN
        ):
            return {
                "save_id": save_id,
                "currency": existing.currency,
                "status": existing.status,
                "confidence": existing.confidence,
                "reason": "保留用户显式声明：自动识别没有字段证据，不得覆盖人工声明",
                "evidence": evidence,
                "detected_at": iso(utcnow()),
                "rule": "用户声明优先于证据不足的自动识别",
            }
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
        save = db.get(FmSave, save_id)
        if save is not None:
            try:
                from . import engine

                payload["display_sync"] = engine.sync_display_currency_from_save(
                    db, user_id=save.user_id, currency=decision["currency"]
                )
            except Exception as exc:  # noqa: BLE001 - 展示同步失败不回滚识别结果
                payload["display_sync"] = {
                    "applied": False,
                    "reason": f"{type(exc).__name__}: {exc}",
                }
    return payload


def declare_save_currency(
    db: Session,
    save_id: int,
    currency: str,
    *,
    declared_by: str = "local",
    note: str | None = None,
) -> dict[str, Any]:
    """用户显式声明存档货币。

    FM27 fmsave 不声明存档币种（见 ``fm27_transfer_forensics.constants``），
    自动识别在真实存档上只能是 ``UNKNOWN``。用户声明是唯一可追溯的人工证据，
    因此写为 ``CONFIRMED`` + ``source=user_declared``，并保留此前的识别证据，
    便于审计与撤销。自动识别不会把该声明再当作“字段证据”，避免循环论证。
    """
    code = normalize_currency(currency)
    if code not in SUPPORTED_CURRENCIES:
        raise ValueError(f"不支持的币种：{currency!r}")
    profile = db.scalar(select(SaveCurrencyProfile).where(SaveCurrencyProfile.fm_save_id == save_id))
    previous: dict[str, Any] = {}
    if profile is None:
        profile = SaveCurrencyProfile(fm_save_id=save_id)
        db.add(profile)
    else:
        try:
            previous = json.loads(profile.evidence_json or "{}")
        except ValueError:
            previous = {}
    payload = {
        "save_id": save_id,
        "currency": code,
        "status": SAVE_CURRENCY_CONFIRMED,
        "confidence": 1.0,
        "reason": "用户显式声明存档货币（人工证据，不是自动识别）",
        "evidence": {
            "source": SAVE_CURRENCY_SOURCE_USER,
            "declared_by": declared_by,
            "note": note,
            "previous_status": previous.get("status"),
            "previous_currency": previous.get("currency"),
        },
        "detected_at": iso(utcnow()),
        "rule": "用户声明可覆盖 UNKNOWN，但保留此前证据；金额本身永不被改写",
    }
    profile.currency = code
    profile.status = SAVE_CURRENCY_CONFIRMED
    profile.confidence = 1.0
    profile.source = SAVE_CURRENCY_SOURCE_USER
    profile.evidence_json = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    profile.detected_at = utcnow()
    db.flush()
    return payload


def resolved_currency(db: Session, save_id: int) -> dict[str, Any]:
    """返回当前可用于金额解释的存档币种。

    只有 ``CONFIRMED`` / ``DETECTED`` 且币种受支持时才给出代码；
    ``UNKNOWN`` / ``CONFLICT`` 返回 ``None``，调用方必须放弃跨币种比较。
    """
    profile = db.scalar(select(SaveCurrencyProfile).where(SaveCurrencyProfile.fm_save_id == save_id))
    if profile is None:
        return {"currency": None, "status": SAVE_CURRENCY_UNKNOWN, "source": None, "confidence": None}
    code = normalize_currency(profile.currency)
    usable = (
        code in SUPPORTED_CURRENCIES
        and profile.status in {SAVE_CURRENCY_CONFIRMED, SAVE_CURRENCY_DETECTED}
    )
    return {
        "currency": code if usable else None,
        "status": profile.status,
        "source": profile.source,
        "confidence": profile.confidence,
    }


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
