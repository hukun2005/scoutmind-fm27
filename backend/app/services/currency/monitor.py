"""FM27 货币偏好变化监测（V4.5.6）。

设计原则：

* 只读：只读取 ``Preferences/version*/selected_currency.xml`` 等文件；
* 低频轮询：由后台同步 ``tick`` 调用，不单独创建高频线程，不干扰游戏；
* 无效文件不覆盖有效状态：读取失败/索引缺失时保留最近一次有效快照；
* 按存档隔离：只有偏好文件里的 ``last_saved_game`` 与目标存档一致时才应用，
  避免“另一个存档设置变化”污染当前存档；
* 只有 VERIFIED 且构建匹配的校准才写存档货币，其余保持原状并记录原因。
"""

from __future__ import annotations

import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import FmSave, SaveCurrencyProfile
from ...utils import utcnow
from . import calibration, fm_preferences
from .constants import SAVE_CURRENCY_DETECTED
from .engine import (
    CURRENCY_STATUS_BUILD_MISMATCH,
    CURRENCY_STATUS_FM27_DETECTED,
    CURRENCY_STATUS_UNRESOLVED,
)

#: 最近变化历史最多保留多少条（内存态，不落库）。
MAX_HISTORY = 20


@dataclass
class CurrencyPreferenceMonitorState:
    fingerprint: str | None = None
    selected_currency_index: int | None = None
    available: bool = False
    last_valid: dict[str, Any] | None = None
    last_change_at: str | None = None
    last_poll_at: str | None = None
    change_count: int = 0
    history: list[dict[str, Any]] = field(default_factory=list)
    last_error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class CurrencyPreferenceMonitor:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state = CurrencyPreferenceMonitorState()

    # ------------------------------------------------------------------ 轮询
    def poll(self) -> dict[str, Any]:
        """读取一次偏好文件；只在指纹变化时记录事件。"""
        try:
            snapshot = fm_preferences.read_currency_preference()
        except Exception as exc:  # noqa: BLE001 - 监测失败不能影响后台同步
            with self._lock:
                self._state.last_error = f"{type(exc).__name__}: {exc}"
                self._state.last_poll_at = _now()
            return {"changed": False, "error": self._state.last_error}
        now = _now()
        with self._lock:
            state = self._state
            state.last_poll_at = now
            state.available = snapshot.available
            if not snapshot.available or snapshot.selected_currency_index is None:
                # 无效文件/索引缺失：不覆盖最近一次有效快照。
                state.last_error = snapshot.mapping_reason
                return {
                    "changed": False,
                    "available": False,
                    "kept_previous": state.last_valid is not None,
                }
            changed = snapshot.fingerprint != state.fingerprint
            state.fingerprint = snapshot.fingerprint
            state.selected_currency_index = snapshot.selected_currency_index
            state.last_valid = snapshot.to_dict()
            state.last_error = None
            if changed:
                state.change_count += 1
                state.last_change_at = now
                state.history.append(
                    {
                        "at": now,
                        "fingerprint": snapshot.fingerprint,
                        "selected_currency_index": snapshot.selected_currency_index,
                        "last_saved_game": snapshot.last_saved_game,
                    }
                )
                del state.history[:-MAX_HISTORY]
            return {
                "changed": changed,
                "available": True,
                "selected_currency_index": snapshot.selected_currency_index,
                "fingerprint": snapshot.fingerprint,
            }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self._state.to_dict()

    # ------------------------------------------------------------ 应用到存档
    def apply_to_save(
        self,
        db: Session,
        save: FmSave,
        *,
        snapshot: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """把已验证的偏好索引应用到指定存档（按 last_saved_game 隔离）。

        返回应用结果；任何不确定情况都保持现有货币不变。
        """
        data = snapshot
        if data is None:
            with self._lock:
                data = self._state.last_valid
        if not data:
            return {"applied": False, "reason": "没有可用的偏好快照"}
        index = data.get("selected_currency_index")
        build = save.game_build
        resolution = calibration.resolve_index(index, game_build=build, db=db)
        scope = self._scope_match(data.get("last_saved_game"), save)
        if resolution.status == "BUILD_MISMATCH":
            currency_status = CURRENCY_STATUS_BUILD_MISMATCH
        elif resolution.verified:
            currency_status = CURRENCY_STATUS_FM27_DETECTED
        else:
            currency_status = CURRENCY_STATUS_UNRESOLVED
        result: dict[str, Any] = {
            "save_id": save.id,
            "index": index,
            "game_build": build,
            "scope_match": scope,
            "resolution": resolution.to_dict(),
            "currency_status": currency_status,
        }
        if not scope:
            return {
                **result,
                "applied": False,
                "reason": "偏好文件对应的是另一个存档；不得跨存档应用",
            }
        if not resolution.verified or resolution.iso is None:
            return {
                **result,
                "applied": False,
                "reason": resolution.reason,
            }
        profile = db.scalar(
            select(SaveCurrencyProfile).where(SaveCurrencyProfile.fm_save_id == save.id)
        )
        if profile is not None and profile.source == "user_declared":
            return {
                **result,
                "applied": False,
                "reason": "存档货币由用户显式声明，自动校准不覆盖人工证据",
            }
        if profile is None:
            profile = SaveCurrencyProfile(fm_save_id=save.id)
            db.add(profile)
        profile.currency = resolution.iso
        profile.status = SAVE_CURRENCY_DETECTED
        profile.confidence = 0.9
        profile.source = "fm27_preferences"
        profile.evidence_json = _json(
            {
                "selected_currency_index": index,
                "fingerprint": data.get("fingerprint"),
                "directory": data.get("directory"),
                "last_saved_game": data.get("last_saved_game"),
                "calibration": resolution.calibration.to_dict()
                if resolution.calibration
                else None,
                "applied_at": _now(),
                "rule": "只有 VERIFIED_MAPPING + 构建匹配才自动应用",
            }
        )
        profile.detected_at = utcnow()
        db.flush()
        display_sync = self._sync_display_currency(db, save, resolution.iso)
        return {
            **result,
            "applied": True,
            "currency": resolution.iso,
            "display_sync": display_sync,
            "note": "自动识别只解释币种，不修改任何原始金额或历史汇率。",
        }

    @staticmethod
    def _sync_display_currency(
        db: Session, save: FmSave, currency: str | None
    ) -> dict[str, Any]:
        """把存档币种同步到全局显示币种；失败只记录，不影响存档识别。"""
        try:
            from . import engine

            return engine.sync_display_currency_from_save(
                db, user_id=save.user_id, currency=currency
            )
        except Exception as exc:  # noqa: BLE001 - 展示同步失败不能回滚存档识别
            return {"applied": False, "reason": f"{type(exc).__name__}: {exc}"}

    @staticmethod
    def _scope_match(last_saved_game: str | None, save: FmSave) -> bool:
        if not last_saved_game:
            # 偏好文件未记录最近存档：不据此跨存档应用。
            return False
        try:
            stem = Path(str(last_saved_game).replace("\\", "/")).stem
        except Exception:  # noqa: BLE001
            return False
        return stem.strip().lower() == (save.name or "").strip().lower()


_monitor: CurrencyPreferenceMonitor | None = None
_monitor_lock = threading.Lock()


def get_currency_monitor() -> CurrencyPreferenceMonitor:
    global _monitor
    with _monitor_lock:
        if _monitor is None:
            _monitor = CurrencyPreferenceMonitor()
        return _monitor


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(value: dict[str, Any]) -> str:
    import json

    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


__all__ = [
    "CurrencyPreferenceMonitor",
    "CurrencyPreferenceMonitorState",
    "get_currency_monitor",
]
