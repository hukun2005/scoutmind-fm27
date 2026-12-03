"""统一货币引擎：原始金额 → 显示币种 / AI 标准化币种。

规则（与任务书一致）：

* 一切换算使用 :class:`decimal.Decimal`，禁止用 float 累加；
* 历史交易按交易日期取汇率（``effective_date <= 交易日期`` 的最近快照），
  没有可靠历史汇率时保留原始金额并标记 ``RATE_UNAVAILABLE``；
* 未知/缺失币种不参与跨币种比较，状态为 ``UNKNOWN_CURRENCY``；
* 汇率过期仍然可用（离线），但返回 ``stale=True`` 与来源、时间；
* 显示币种只是偏好，不写回任何原始金额。

本模块不做网络请求；在线汇率由 :mod:`app.services.currency.providers` 负责。
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import (
    CurrencyConversion,
    CurrencyDisplayPreference,
    CurrencyRateSnapshot,
)
from ...utils import iso, utcnow
from .constants import (
    BASE_CURRENCY,
    CONVERSION_CONVERTED,
    CONVERSION_INVALID_AMOUNT,
    CONVERSION_RATE_UNAVAILABLE,
    CONVERSION_SAME_CURRENCY,
    CONVERSION_UNKNOWN_CURRENCY,
    RATE_QUANT,
    STALE_AFTER_DAYS,
    SUPPORTED_CURRENCIES,
    TRUST_UNVERIFIED,
    normalize_currency,
    quantize_amount,
    quantize_rate,
    to_decimal,
)

#: 进程内汇率缓存；写操作会显式失效。键包含快照 id，避免不同日期互相污染。
_RATE_CACHE: dict[tuple[str, str, str, int], Decimal] = {}

#: V4.5.7 货币模式：默认跟随 FM27；只有用户明确选择才进入独立显示。
CURRENCY_MODE_FOLLOW = "follow_fm27"
CURRENCY_MODE_INDEPENDENT = "independent"
CURRENCY_MODES = (CURRENCY_MODE_FOLLOW, CURRENCY_MODE_INDEPENDENT)

#: V4.5.7 统一货币状态字段。
CURRENCY_STATUS_FM27_DETECTED = "FM27_DETECTED"
CURRENCY_STATUS_USER_OVERRIDE = "USER_DISPLAY_OVERRIDE"
CURRENCY_STATUS_UNRESOLVED = "UNRESOLVED"
CURRENCY_STATUS_BUILD_MISMATCH = "BUILD_MISMATCH"
CURRENCY_STATUS_PREFERENCE_UNAVAILABLE = "PREFERENCE_UNAVAILABLE"


def invalidate_cache() -> None:
    """汇率快照写入/删除后调用。"""
    _RATE_CACHE.clear()


@dataclass(frozen=True)
class RateResolution:
    """一次汇率查询的结果。``rate`` 为空表示不可换算。"""

    rate: Decimal | None
    rate_date: date | None
    source: str | None
    snapshot_id: int | None
    stale: bool
    message: str | None = None


@dataclass(frozen=True)
class Conversion:
    """带完整追溯信息的金额换算结果。"""

    status: str
    original_amount: Decimal | None
    original_currency: str | None
    target_currency: str
    converted_amount: Decimal | None
    rate: Decimal | None
    rate_date: date | None
    rate_source: str | None
    rate_snapshot_id: int | None
    stale: bool
    message: str | None = None

    @property
    def ok(self) -> bool:
        return self.status in {CONVERSION_CONVERTED, CONVERSION_SAME_CURRENCY}

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        for key in ("original_amount", "converted_amount", "rate"):
            value = payload[key]
            payload[key] = None if value is None else str(value)
        payload["rate_date"] = iso(self.rate_date)
        return payload


def _parse_rates(raw: str | None) -> dict[str, Decimal]:
    try:
        payload = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    if not isinstance(payload, dict):
        return {}
    result: dict[str, Decimal] = {}
    for key, value in payload.items():
        code = normalize_currency(str(key))
        rate = to_decimal(value)
        if code and rate is not None and rate > 0:
            result[code] = rate
    return result


def latest_snapshot(db: Session, base: str = BASE_CURRENCY) -> CurrencyRateSnapshot | None:
    """返回基准币种最新的一份汇率快照（按生效日期，其次按获取时间）。"""
    return db.scalars(
        select(CurrencyRateSnapshot)
        .where(CurrencyRateSnapshot.base_currency == base)
        .order_by(
            CurrencyRateSnapshot.effective_date.desc(),
            CurrencyRateSnapshot.fetched_at.desc(),
            CurrencyRateSnapshot.id.desc(),
        )
        .limit(1)
    ).first()


def snapshot_on_or_before(
    db: Session, on_date: date, base: str = BASE_CURRENCY
) -> CurrencyRateSnapshot | None:
    """严格按交易日取历史汇率：没有当日或更早的快照时返回 ``None``，绝不用今天顶替。"""
    return db.scalars(
        select(CurrencyRateSnapshot)
        .where(
            CurrencyRateSnapshot.base_currency == base,
            CurrencyRateSnapshot.effective_date <= on_date,
        )
        .order_by(
            CurrencyRateSnapshot.effective_date.desc(),
            CurrencyRateSnapshot.fetched_at.desc(),
            CurrencyRateSnapshot.id.desc(),
        )
        .limit(1)
    ).first()


def load_snapshot_series(
    db: Session, base: str = BASE_CURRENCY
) -> list[CurrencyRateSnapshot]:
    """一次性预加载某基准币种的全部汇率快照（按生效日期倒序）。

    批量归一化时配合 :func:`resolve_rate` 的 ``series`` 参数使用，
    避免每笔交易都查询一次数据库。
    """
    return list(
        db.scalars(
            select(CurrencyRateSnapshot)
            .where(CurrencyRateSnapshot.base_currency == base)
            .order_by(
                CurrencyRateSnapshot.effective_date.desc(),
                CurrencyRateSnapshot.fetched_at.desc(),
                CurrencyRateSnapshot.id.desc(),
            )
        )
    )


def _snapshot_from_series(
    series: list[CurrencyRateSnapshot], on_date: date | None
) -> CurrencyRateSnapshot | None:
    if not series:
        return None
    if on_date is None:
        return series[0]
    for snapshot in series:  # 已按 effective_date 倒序
        if snapshot.effective_date <= on_date:
            return snapshot
    return None


def resolve_rate(
    db: Session,
    target: str,
    *,
    base: str = BASE_CURRENCY,
    on_date: date | None = None,
    series: list[CurrencyRateSnapshot] | None = None,
) -> RateResolution:
    """解析 1 单位基准币种可兑换的目标币种数量。

    ``series`` 非空时使用预加载快照，不再逐次查询数据库。
    """
    code = normalize_currency(target)
    if code is None:
        return RateResolution(None, None, None, None, False, "币种代码无效")
    if code == base:
        return RateResolution(Decimal("1"), on_date, "identity", None, False)
    if series is not None:
        snapshot = _snapshot_from_series(series, on_date)
    else:
        snapshot = (
            snapshot_on_or_before(db, on_date, base)
            if on_date
            else latest_snapshot(db, base)
        )
    if snapshot is None:
        reason = (
            f"没有 {on_date.isoformat()} 及之前的历史汇率快照"
            if on_date
            else "尚未加载任何汇率快照"
        )
        return RateResolution(None, None, None, None, False, reason)
    rate = _parse_rates(snapshot.rates_json).get(code)
    if rate is None or rate <= 0:
        return RateResolution(
            None, snapshot.effective_date, snapshot.source, snapshot.id, False, f"快照中缺少 {code} 汇率"
        )
    reference = on_date or date.today()
    stale = (reference - snapshot.effective_date) > timedelta(days=STALE_AFTER_DAYS)
    return RateResolution(
        quantize_rate(rate),
        snapshot.effective_date,
        snapshot.source,
        snapshot.id,
        stale,
        "汇率已过期，已使用最近一次有效快照" if stale else None,
    )


def convert(
    amount: object,
    from_currency: str | None,
    to_currency: str,
    *,
    db: Session,
    on_date: date | None = None,
    series: list[CurrencyRateSnapshot] | None = None,
) -> Conversion:
    """把金额从原始币种换算到目标币种；失败时 ``converted_amount`` 恒为 ``None``。"""
    target = normalize_currency(to_currency) or BASE_CURRENCY
    source = normalize_currency(from_currency)
    original = to_decimal(amount)
    if original is None:
        return Conversion(
            CONVERSION_INVALID_AMOUNT, None, source, target, None, None, None, None, None, False,
            "金额缺失或不是有限数字",
        )
    if source is None or source not in SUPPORTED_CURRENCIES:
        return Conversion(
            CONVERSION_UNKNOWN_CURRENCY, original, source, target, None, None, None, None, None, False,
            f"原始币种 {from_currency!r} 未知或不受支持：不参与跨币种换算",
        )
    if target not in SUPPORTED_CURRENCIES:
        return Conversion(
            CONVERSION_UNKNOWN_CURRENCY, original, source, target, None, None, None, None, None, False,
            f"目标币种 {to_currency!r} 未知或不受支持",
        )
    if source == target:
        return Conversion(
            CONVERSION_SAME_CURRENCY, original, source, target, original, Decimal("1"),
            on_date, "identity", None, False,
        )
    # 通用路径：先按"1 基准币种 = X 源币种"把源金额折回基准，再换到目标币种。
    # 这样 USD→CNY、GBP→EUR 都不需要额外的交叉汇率表，且误差只来自两次 Decimal 运算。
    target_resolution = resolve_rate(db, target, on_date=on_date, series=series)
    source_resolution = (
        RateResolution(Decimal("1"), on_date, "identity", None, False)
        if source == BASE_CURRENCY
        else resolve_rate(db, source, on_date=on_date, series=series)
    )
    if target_resolution.rate is None or source_resolution.rate is None:
        failed = target_resolution if target_resolution.rate is None else source_resolution
        return Conversion(
            CONVERSION_RATE_UNAVAILABLE, original, source, target, None, None,
            failed.rate_date, failed.source, failed.snapshot_id, False,
            failed.message or "缺少可用汇率，保留原始金额",
        )
    combined = quantize_rate(target_resolution.rate / source_resolution.rate)
    converted = quantize_amount(original * combined)
    # 汇率日期必须来自真正提供汇率的快照；identity（同币种/基准币种）没有快照，
    # 不能把自己的 on_date 当成汇率日期，否则追溯信息会指向错误的一天。
    if target_resolution.snapshot_id is not None:
        reference = target_resolution
    elif source_resolution.snapshot_id is not None:
        reference = source_resolution
    else:
        reference = target_resolution if target_resolution.rate_date else source_resolution
    return Conversion(
        CONVERSION_CONVERTED,
        original,
        source,
        target,
        converted,
        combined,
        reference.rate_date,
        reference.source,
        reference.snapshot_id,
        target_resolution.stale or source_resolution.stale,
        target_resolution.message or source_resolution.message,
    )


def upsert_snapshot(
    db: Session,
    *,
    rates: dict[str, Decimal | float | str],
    source: str,
    effective_date: date | None = None,
    fetched_at: datetime | None = None,
    base: str = BASE_CURRENCY,
    is_manual: bool = False,
    notes: str | None = None,
) -> CurrencyRateSnapshot:
    """幂等写入一份汇率快照：同一基准 + 生效日期 + 来源只保留一行。"""
    day = effective_date or date.today()
    base_code = normalize_currency(base) or BASE_CURRENCY
    normalized: dict[str, str] = {base_code: "1"}
    for code, value in rates.items():
        key = normalize_currency(code)
        decimal = to_decimal(value)
        if key and decimal is not None and decimal > 0:
            normalized[key] = str(quantize_rate(decimal))
    existing = db.scalar(
        select(CurrencyRateSnapshot).where(
            CurrencyRateSnapshot.base_currency == base_code,
            CurrencyRateSnapshot.effective_date == day,
            CurrencyRateSnapshot.source == source,
        )
    )
    if existing is None:
        existing = CurrencyRateSnapshot(
            base_currency=base_code,
            effective_date=day,
            rates_json=json.dumps(normalized, ensure_ascii=False, sort_keys=True),
            source=source,
            fetched_at=fetched_at or utcnow(),
            rate_version=1,
            is_manual=is_manual,
            notes=notes,
        )
        db.add(existing)
    else:
        existing.rates_json = json.dumps(normalized, ensure_ascii=False, sort_keys=True)
        existing.fetched_at = fetched_at or utcnow()
        existing.rate_version = int(existing.rate_version or 0) + 1
        existing.is_manual = is_manual
        existing.notes = notes
    db.flush()
    invalidate_cache()
    return existing


def record_normalization(
    db: Session,
    *,
    save_id: int,
    scope_type: str,
    scope_id: int,
    amount: object,
    currency: str | None,
    target_currency: str = BASE_CURRENCY,
    on_date: date | None = None,
    trust: str = TRUST_UNVERIFIED,
    evidence: dict[str, Any] | None = None,
    flush: bool = True,
    existing: dict[tuple[str, int, str], CurrencyConversion] | None = None,
    rate_series: list[CurrencyRateSnapshot] | None = None,
) -> CurrencyConversion:
    """把一次 AI 金额归一化写入可追溯表（幂等）。

    未换算成功也写一行：保留原始金额与失败原因，避免“没记录”被误读为“没有金额”。
    ``rate_series`` 为批量预加载的历史汇率快照，避免逐笔查询。
    """
    conversion = convert(
        amount,
        currency,
        target_currency,
        db=db,
        on_date=on_date,
        series=rate_series,
    )
    target = normalize_currency(target_currency) or BASE_CURRENCY
    key = (scope_type, int(scope_id), target)
    if existing is not None:
        # 批量场景：调用方预先加载该存档的归一化记录，避免每行一次 SELECT。
        row = existing.get(key)
    else:
        row = db.scalar(
            select(CurrencyConversion).where(
                CurrencyConversion.fm_save_id == save_id,
                CurrencyConversion.scope_type == scope_type,
                CurrencyConversion.scope_id == scope_id,
                CurrencyConversion.target_currency == target,
            )
        )
    payload = json.dumps(
        {
            **(evidence or {}),
            "message": conversion.message,
            "stale": conversion.stale,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    if row is None:
        row = CurrencyConversion(
            fm_save_id=save_id,
            scope_type=scope_type,
            scope_id=scope_id,
            target_currency=target,
        )
        db.add(row)
        if existing is not None:
            existing[key] = row
    row.original_amount = conversion.original_amount
    row.original_currency = conversion.original_currency
    row.converted_amount = conversion.converted_amount
    row.rate = conversion.rate
    row.rate_date = conversion.rate_date
    row.rate_source = conversion.rate_source
    row.rate_snapshot_id = conversion.rate_snapshot_id
    row.status = conversion.status
    row.trust = trust
    row.converted_at = utcnow()
    row.evidence_json = payload
    # 批量导入时可关闭逐条 flush，由调用方按批提交，避免 O(n) 次往返。
    if flush:
        db.flush()
    return row


def conversion_payload(row: CurrencyConversion | None) -> dict[str, Any] | None:
    """序列化归一化记录，金额以字符串返回（前端/测试都不丢精度）。"""
    if row is None:
        return None
    return {
        "scope_type": row.scope_type,
        "scope_id": row.scope_id,
        "original_amount": None if row.original_amount is None else str(row.original_amount),
        "original_currency": row.original_currency,
        "target_currency": row.target_currency,
        "converted_amount": None if row.converted_amount is None else str(row.converted_amount),
        "rate": None if row.rate is None else str(row.rate),
        "rate_date": iso(row.rate_date),
        "rate_source": row.rate_source,
        "status": row.status,
        "trust": row.trust,
        "converted_at": iso(row.converted_at),
        "evidence": json.loads(row.evidence_json or "{}"),
    }


def get_display_preference(db: Session, user_id: int) -> CurrencyDisplayPreference:
    """读取/创建全局显示币种偏好（每用户一行）。"""
    row = db.scalar(
        select(CurrencyDisplayPreference).where(CurrencyDisplayPreference.user_id == user_id)
    )
    if row is None:
        row = CurrencyDisplayPreference(
            user_id=user_id,
            display_currency=BASE_CURRENCY,
            source="default",
            mode=CURRENCY_MODE_FOLLOW,
            show_original=True,
            show_rate_source=True,
        )
        db.add(row)
        db.flush()
    return row


def set_display_preference(
    db: Session,
    user_id: int,
    *,
    display_currency: str,
    mode: str | None = None,
    show_original: bool | None = None,
    show_rate_source: bool | None = None,
) -> CurrencyDisplayPreference:
    code = normalize_currency(display_currency)
    if code not in SUPPORTED_CURRENCIES:
        raise ValueError(f"不支持的显示币种 {display_currency!r}")
    if mode is not None and mode not in CURRENCY_MODES:
        raise ValueError(f"不支持的货币模式 {mode!r}")
    row = get_display_preference(db, user_id)
    row.display_currency = code
    if mode is not None:
        row.mode = mode
    # 只有“独立显示”模式下的手动选择才记为 user；跟随模式下由游戏检测接管。
    row.source = "user" if row.mode == CURRENCY_MODE_INDEPENDENT else "save_detection"
    if show_original is not None:
        row.show_original = bool(show_original)
    if show_rate_source is not None:
        row.show_rate_source = bool(show_rate_source)
    db.flush()
    return row


def set_currency_mode(
    db: Session, user_id: int, mode: str
) -> CurrencyDisplayPreference:
    """切换货币模式；切回“跟随 FM27”时立即重新读取游戏当前货币。"""
    if mode not in CURRENCY_MODES:
        raise ValueError(f"不支持的货币模式 {mode!r}")
    row = get_display_preference(db, user_id)
    row.mode = mode
    if mode == CURRENCY_MODE_INDEPENDENT:
        row.source = "user"
    else:
        # 跟随模式：清掉旧的人工标记，交给下一次游戏检测覆盖。
        row.source = "save_detection"
    db.flush()
    return row


def sync_display_currency_from_save(
    db: Session, *, user_id: int, currency: str | None
) -> dict[str, Any]:
    """把识别到的存档币种同步为全局显示币种（不修改任何原始金额）。

    V4.5.7 规则：

    * ``mode=follow_fm27``（默认）：FM27 当前货币优先，覆盖旧的 ``source=user``；
    * ``mode=independent``：用户明确选择的独立显示模式，自动同步不得覆盖；
    * 返回统一状态字段：``FM27_DETECTED`` / ``USER_DISPLAY_OVERRIDE`` /
      ``UNRESOLVED`` / ``BUILD_MISMATCH`` / ``PREFERENCE_UNAVAILABLE``。
    """
    row = get_display_preference(db, user_id)
    mode = getattr(row, "mode", None) or CURRENCY_MODE_FOLLOW
    if not currency:
        return {
            "applied": False,
            "status": CURRENCY_STATUS_UNRESOLVED,
            "display_currency": row.display_currency,
            "source": row.source,
            "mode": mode,
            "reason": "存档币种未知：保持当前显示币种",
        }
    code = normalize_currency(currency)
    if code not in SUPPORTED_CURRENCIES:
        return {
            "applied": False,
            "status": CURRENCY_STATUS_UNRESOLVED,
            "display_currency": row.display_currency,
            "source": row.source,
            "mode": mode,
            "reason": f"不支持的币种 {currency!r}：保持当前显示币种",
        }
    if mode == CURRENCY_MODE_INDEPENDENT:
        return {
            "applied": False,
            "status": CURRENCY_STATUS_USER_OVERRIDE,
            "display_currency": row.display_currency,
            "source": row.source,
            "mode": mode,
            "reason": "用户已选择独立显示模式，自动同步不覆盖",
        }
    if row.display_currency == code and row.source == "save_detection":
        return {
            "applied": False,
            "status": CURRENCY_STATUS_FM27_DETECTED,
            "display_currency": code,
            "source": row.source,
            "mode": mode,
            "reason": "显示币种已是 FM27 当前币种",
        }
    previous = row.display_currency
    row.display_currency = code
    row.source = "save_detection"
    row.mode = CURRENCY_MODE_FOLLOW
    db.flush()
    return {
        "applied": True,
        "status": CURRENCY_STATUS_FM27_DETECTED,
        "previous_display_currency": previous,
        "display_currency": code,
        "source": "save_detection",
        "mode": CURRENCY_MODE_FOLLOW,
        "note": "只更新全局展示设置；原始金额、币种与历史汇率均未修改。",
    }


def rates_summary(db: Session, base: str = BASE_CURRENCY) -> dict[str, Any]:
    """当前汇率状态：可用性、来源、时间、过期与缺失币种。"""
    snapshot = latest_snapshot(db, base)
    if snapshot is None:
        return {
            "available": False,
            "base_currency": base,
            "rates": {},
            "source": None,
            "fetched_at": None,
            "effective_date": None,
            "stale": True,
            "missing": list(SUPPORTED_CURRENCIES),
            "message": "尚未加载汇率：金额只能显示原始值",
        }
    rates = {code: str(value) for code, value in _parse_rates(snapshot.rates_json).items()}
    reference = date.today()
    stale = (reference - snapshot.effective_date) > timedelta(days=STALE_AFTER_DAYS)
    missing = [code for code in SUPPORTED_CURRENCIES if code not in rates and code != base]
    return {
        "available": True,
        "base_currency": base,
        "rates": rates,
        "source": snapshot.source,
        "fetched_at": iso(snapshot.fetched_at),
        "effective_date": iso(snapshot.effective_date),
        "stale": stale,
        "missing": missing,
        "message": "汇率已过期，继续使用最近一次有效快照" if stale else None,
    }


def supported_catalog() -> list[dict[str, str]]:
    from .constants import CURRENCY_LABELS, CURRENCY_SYMBOLS

    return [
        {"code": code, "label": CURRENCY_LABELS.get(code, code), "symbol": CURRENCY_SYMBOLS.get(code, code)}
        for code in SUPPORTED_CURRENCIES
    ]


__all__ = [
    "Conversion",
    "RateResolution",
    "convert",
    "conversion_payload",
    "get_display_preference",
    "invalidate_cache",
    "latest_snapshot",
    "rates_summary",
    "record_normalization",
    "resolve_rate",
    "set_display_preference",
    "snapshot_on_or_before",
    "supported_catalog",
    "sync_display_currency_from_save",
    "upsert_snapshot",
]
