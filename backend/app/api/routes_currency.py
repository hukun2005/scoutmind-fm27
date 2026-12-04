"""V4.5.4 全局货币 API。

所有金额接口都返回可追溯信息（原始金额、币种、汇率、汇率日期、来源、状态）。
未知币种/缺失汇率时 ``converted_amount`` 为 ``null``，绝不返回编造数字。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import CurrencyConversion, FmSave, Transfer, TransferClause, User
from ..services.currency import calibration, detection, engine, fm_preferences, monitor, providers
from ..services.currency.constants import BASE_CURRENCY, SUPPORTED_CURRENCIES, normalize_currency
from .deps import get_active_save, get_current_user

router = APIRouter()


def _ensure_rates(db: Session) -> None:
    """首次访问时提供离线真实快照，保证金额可见且来源可追溯。"""
    try:
        providers.ensure_bundled_snapshot(db)
    except Exception:  # pragma: no cover - 快照写入失败不应阻断读取接口
        db.rollback()


def _derive_currency_status(mode: str, snapshot) -> str:
    """统一货币状态：独立模式优先，其次按偏好文件/校准/构建判定。"""
    if mode == engine.CURRENCY_MODE_INDEPENDENT:
        return engine.CURRENCY_STATUS_USER_OVERRIDE
    if not snapshot.available:
        return engine.CURRENCY_STATUS_PREFERENCE_UNAVAILABLE
    resolution = snapshot.mapping_resolution or {}
    if resolution.get("status") == "BUILD_MISMATCH":
        return engine.CURRENCY_STATUS_BUILD_MISMATCH
    if snapshot.detected_iso:
        return engine.CURRENCY_STATUS_FM27_DETECTED
    return engine.CURRENCY_STATUS_UNRESOLVED


@router.get("/currency/config", summary="货币系统配置（基准币种、支持列表、显示偏好、汇率状态）")
def currency_config(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    _ensure_rates(db)
    preference = engine.get_display_preference(db, user.id)
    snapshot = fm_preferences.read_currency_preference(game_build=save.game_build, db=db)
    db.commit()
    return {
        "base_currency": BASE_CURRENCY,
        "supported": engine.supported_catalog(),
        "preference": {
            "display_currency": preference.display_currency,
            "mode": preference.mode,
            "source": preference.source,
            "show_original": preference.show_original,
            "show_rate_source": preference.show_rate_source,
        },
        "currency_status": _derive_currency_status(preference.mode, snapshot),
        "game_build": save.game_build,
        "rates": engine.rates_summary(db),
        "rules": {
            "original_amount_immutable": True,
            "historical_rate_required": True,
            "unknown_currency_never_assumed": True,
            "decimal_math": True,
            "default_mode": engine.CURRENCY_MODE_FOLLOW,
        },
    }


@router.get("/currency/rates", summary="当前汇率快照")
def currency_rates(db: Session = Depends(get_db)) -> dict[str, Any]:
    _ensure_rates(db)
    return engine.rates_summary(db)


@router.post("/currency/rates/refresh", summary="在线刷新汇率（失败保留旧快照）")
def refresh_rates(db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        snapshot = providers.refresh_online_rates(db)
        db.commit()
    except providers.RateProviderError as exc:
        db.rollback()
        summary = engine.rates_summary(db)
        raise HTTPException(
            status_code=502,
            detail={
                "code": "rate_provider_unavailable",
                "message": str(exc),
                "details": {"cached": summary},
            },
        ) from exc
    return {**snapshot, "summary": engine.rates_summary(db)}


@router.post("/currency/rates/manual", summary="手动设置汇率（以 EUR 为基准）")
def manual_rates(payload: dict[str, Any], db: Session = Depends(get_db)) -> dict[str, Any]:
    rates = payload.get("rates")
    if not isinstance(rates, dict) or not rates:
        raise HTTPException(status_code=422, detail={"code": "invalid_rates", "message": "rates 必须是非空对象"})
    normalized: dict[str, Any] = {}
    for code, value in rates.items():
        key = normalize_currency(str(code))
        if key not in SUPPORTED_CURRENCIES:
            raise HTTPException(
                status_code=422, detail={"code": "unsupported_currency", "message": f"不支持的币种 {code}"}
            )
        try:
            number = Decimal(str(value))
        except ArithmeticError as exc:
            raise HTTPException(
                status_code=422, detail={"code": "invalid_rate", "message": f"{code} 的汇率不是数字"}
            ) from exc
        if not number.is_finite() or number <= 0:
            raise HTTPException(
                status_code=422, detail={"code": "invalid_rate", "message": f"{code} 的汇率必须大于 0"}
            )
        normalized[key] = str(number)
    effective = payload.get("effective_date")
    try:
        effective_date = date.fromisoformat(str(effective)) if effective else None
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail={"code": "invalid_date", "message": "effective_date 必须是 YYYY-MM-DD"}
        ) from exc
    result = providers.save_manual_rates(db, normalized, effective_date=effective_date)
    return {**result, "summary": engine.rates_summary(db)}


@router.get("/currency/preference", summary="读取全局显示币种偏好")
def get_preference(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    row = engine.get_display_preference(db, user.id)
    snapshot = fm_preferences.read_currency_preference(game_build=save.game_build, db=db)
    db.commit()
    return {
        "display_currency": row.display_currency,
        "mode": row.mode,
        "source": row.source,
        "currency_status": _derive_currency_status(row.mode, snapshot),
        "show_original": row.show_original,
        "show_rate_source": row.show_rate_source,
    }


@router.put("/currency/preference", summary="更新全局显示币种偏好")
def update_preference(
    payload: dict[str, Any],
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    display = payload.get("display_currency")
    mode = payload.get("mode")
    if display is None and mode is None:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_preference", "message": "缺少 display_currency 或 mode"},
        )
    if mode is not None and mode not in engine.CURRENCY_MODES:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_mode", "message": f"不支持的货币模式 {mode!r}"},
        )
    try:
        if display is None:
            row = engine.set_currency_mode(db, user.id, str(mode))
        else:
            row = engine.set_display_preference(
                db,
                user.id,
                display_currency=str(display),
                mode=str(mode) if mode is not None else None,
                show_original=payload.get("show_original"),
                show_rate_source=payload.get("show_rate_source"),
            )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "invalid_currency", "message": str(exc)}) from exc

    # 切回“跟随 FM27”时立即读取游戏当前货币并同步，用户无需逐页重选。
    if row.mode == engine.CURRENCY_MODE_FOLLOW:
        snapshot = fm_preferences.read_currency_preference(game_build=save.game_build, db=db)
        if snapshot.detected_iso:
            engine.sync_display_currency_from_save(
                db, user_id=user.id, currency=snapshot.detected_iso
            )
    snapshot = fm_preferences.read_currency_preference(game_build=save.game_build, db=db)
    db.commit()
    return {
        "display_currency": row.display_currency,
        "mode": row.mode,
        "source": row.source,
        "currency_status": _derive_currency_status(row.mode, snapshot),
        "show_original": row.show_original,
        "show_rate_source": row.show_rate_source,
    }


@router.get("/currency/convert", summary="按日期换算单笔金额（带汇率追溯）")
def convert_amount(
    amount: Decimal = Query(..., description="原始金额"),
    from_currency: str = Query(..., description="原始币种 ISO 代码"),
    to_currency: str = Query(default=BASE_CURRENCY),
    on_date: date | None = Query(default=None, description="历史交易日；为空表示最新汇率"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    conversion = engine.convert(amount, from_currency, to_currency, db=db, on_date=on_date)
    return conversion.to_dict()


@router.get("/currency/save-currency", summary="当前存档货币识别结果与证据")
def save_currency(
    db: Session = Depends(get_db), save: FmSave = Depends(get_active_save)
) -> dict[str, Any]:
    profile = detection.save_currency_profile(db, save.id)
    if profile is None:
        detection.detect_save_currency(db, save.id)
        db.commit()
        profile = detection.save_currency_profile(db, save.id)
    return {
        "save_id": save.id,
        **(profile or {}),
        "fm27_preference": fm_preferences.read_currency_preference(
            game_build=save.game_build, db=db
        ).to_dict(),
        "cross_currency_allowed": bool(profile and profile.get("currency")),
    }


@router.get("/currency/fm27-preferences", summary="FM27 游戏内货币偏好（只读、原始索引 + 校准结果）")
def fm27_currency_preferences(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    """返回游戏偏好中的货币索引、文件指纹与**真实校准结果**。

    游戏构建由后端从当前活动存档自动获取，前端不需要（也不应该）传构建号。
    只有与存档构建匹配的 VERIFIED 校准才会返回 ``detected_iso``。
    """
    snapshot = fm_preferences.read_currency_preference(game_build=save.game_build, db=db)
    preference = engine.get_display_preference(db, user.id)
    db.commit()
    return {
        **snapshot.to_dict(),
        "game_build": save.game_build,
        "build_source": "active_save",
        "currency_mode": preference.mode,
        "display_currency": preference.display_currency,
        "currency_status": _derive_currency_status(preference.mode, snapshot),
        "note": (
            "只读取游戏偏好文件，不修改游戏，不模拟点击；"
            "索引→ISO 只使用有真实证据且构建匹配的校准。"
        ),
    }


@router.get("/currency/calibration", summary="货币索引校准表（真实证据）")
def list_calibration(db: Session = Depends(get_db)) -> dict[str, Any]:
    items = calibration.all_calibrations(db)
    return {
        "items": [item.to_dict() for item in items],
        "verified_count": sum(
            1 for item in items if item.verification == calibration.MAPPING_VERIFIED
        ),
        "rule": "只有 VERIFIED_MAPPING 且游戏构建匹配的条目允许自动应用；其余保持未知。",
    }


@router.get("/currency/preferences/monitor", summary="游戏内货币偏好变化监测状态")
def currency_preference_monitor(
    poll: bool = Query(default=False, description="是否立即读取一次偏好文件"),
) -> dict[str, Any]:
    mon = monitor.get_currency_monitor()
    polled = mon.poll() if poll else None
    state = mon.snapshot()
    return {
        "monitor": state,
        "poll": polled,
        "note": "只读文件；无效文件不会覆盖最近一次有效快照；按 last_saved_game 隔离存档。",
    }


@router.post("/currency/calibration", summary="登记一次真实货币索引校准")
def add_calibration(
    payload: dict[str, Any], db: Session = Depends(get_db)
) -> dict[str, Any]:
    index = payload.get("currency_index")
    iso = payload.get("iso_code") or payload.get("currency")
    if isinstance(index, bool) or not isinstance(index, int) or index < 0:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_index", "message": "currency_index 必须是非负整数"},
        )
    if not iso:
        raise HTTPException(
            status_code=422, detail={"code": "invalid_currency", "message": "缺少 iso_code"}
        )
    verification = str(payload.get("verification") or calibration.MAPPING_VERIFIED)
    source = str(payload.get("source") or "user_confirmation")
    method = str(
        payload.get("method")
        or "用户确认游戏内显示货币，并记录 selected_currency.xml 索引"
    )
    try:
        item = calibration.record_calibration(
            db,
            index=int(index),
            iso=str(iso),
            game_build=payload.get("game_build"),
            source=source,
            method=method,
            verification=verification,
            label=payload.get("label"),
            symbol=payload.get("symbol"),
            evidence=payload.get("evidence") if isinstance(payload.get("evidence"), dict) else {},
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail={"code": "invalid_calibration", "message": str(exc)}
        ) from exc
    db.commit()
    return {
        "calibration": item.to_dict(),
        "note": "校准只解释索引含义，不修改任何历史金额或币种。",
    }


@router.post("/currency/save-currency/declare", summary="显式声明当前存档货币（人工证据）")
def declare_currency(
    payload: dict[str, Any],
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    currency = payload.get("currency")
    if not currency:
        raise HTTPException(
            status_code=422, detail={"code": "invalid_currency", "message": "缺少 currency"}
        )
    try:
        result = detection.declare_save_currency(
            db,
            save.id,
            str(currency),
            declared_by=str(payload.get("declared_by") or "local"),
            note=payload.get("note"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "invalid_currency", "message": str(exc)}) from exc
    db.commit()
    return {
        **result,
        "cross_currency_allowed": True,
        "note": "声明只解释金额币种，不修改任何原始金额；可随时重新识别或覆盖。",
    }


@router.post("/currency/save-currency/detect", summary="重新识别当前存档货币")
def detect_currency(
    db: Session = Depends(get_db), save: FmSave = Depends(get_active_save)
) -> dict[str, Any]:
    result = detection.detect_save_currency(db, save.id)
    db.commit()
    return {**result, "cross_currency_allowed": bool(result.get("currency"))}


@router.get("/currency/coverage", summary="货币覆盖范围与未换算统计")
def coverage(db: Session = Depends(get_db), save: FmSave = Depends(get_active_save)) -> dict[str, Any]:
    _ensure_rates(db)
    transfers = int(
        db.scalar(select(func.count()).select_from(Transfer).where(Transfer.fm_save_id == save.id)) or 0
    )
    with_amount = int(
        db.scalar(
            select(func.count())
            .select_from(Transfer)
            .where(Transfer.fm_save_id == save.id, Transfer.base_fee.is_not(None))
        )
        or 0
    )
    clauses = int(
        db.scalar(
            select(func.count()).select_from(TransferClause).where(TransferClause.fm_save_id == save.id)
        )
        or 0
    )
    clause_amounts = int(
        db.scalar(
            select(func.count())
            .select_from(TransferClause)
            .where(TransferClause.fm_save_id == save.id, TransferClause.amount.is_not(None))
        )
        or 0
    )
    normalized = int(
        db.scalar(
            select(func.count())
            .select_from(CurrencyConversion)
            .where(
                CurrencyConversion.fm_save_id == save.id,
                CurrencyConversion.converted_amount.is_not(None),
            )
        )
        or 0
    )
    statuses = dict(
        db.execute(
            select(CurrencyConversion.status, func.count())
            .where(CurrencyConversion.fm_save_id == save.id)
            .group_by(CurrencyConversion.status)
        ).all()
    )
    return {
        "save_id": save.id,
        "fields": [
            "球员身价",
            "球员估值",
            "转会费",
            "俱乐部预算",
            "球员报价",
            "工资",
            "租借费用",
            "买断费用",
            "强制买断条款",
            "可选买断条款",
            "二次转会分成",
            "出场费用",
            "分期付款",
        ],
        "transfers": transfers,
        "transfers_with_amount": with_amount,
        "clauses": clauses,
        "clauses_with_amount": clause_amounts,
        "normalized_records": normalized,
        "conversion_status_counts": {str(k): int(v) for k, v in statuses.items()},
        "rates": engine.rates_summary(db),
        "note": "所有页面金额必须调用统一货币服务；原始金额永不修改。",
    }


@router.get("/currency/conversions", summary="金额归一化记录（按作用域）")
def list_conversions(
    scope_type: str | None = Query(default=None, max_length=24),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    save: FmSave = Depends(get_active_save),
) -> dict[str, Any]:
    stmt = select(CurrencyConversion).where(CurrencyConversion.fm_save_id == save.id)
    if scope_type:
        stmt = stmt.where(CurrencyConversion.scope_type == scope_type)
    rows = db.scalars(stmt.order_by(CurrencyConversion.id.desc()).limit(limit)).all()
    return {
        "items": [engine.conversion_payload(row) for row in rows],
        "total": len(rows),
        "currency": BASE_CURRENCY,
    }


@router.get("/currency/compatibility", summary="与 PR #57 转会账本的适配状态")
def compatibility() -> dict[str, Any]:
    from ..services import transfer_ledger_adapter

    return transfer_ledger_adapter.capabilities()


__all__ = ["router"]
