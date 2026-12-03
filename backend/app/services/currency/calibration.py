"""FM27 货币索引校准注册表（V4.5.6）。

只登记**有真实证据**的“整数索引 → ISO 4217”映射：

* ``VERIFIED_MAPPING``：有本机真实游戏环境证据（游戏内显示货币 + 偏好文件索引），
  且记录了适用游戏构建；只有该级别允许自动应用到全局货币设置。
* ``UNVERIFIED_MAPPING``：有线索但证据不完整（例如构建不匹配、来源不可复核），
  只能展示，不得自动换算。
* ``UNKNOWN_MAPPING``：没有任何证据，保持未知。

内置条目来自 2026-12-03 的真实校准：

    用户在游戏内确认显示货币为欧元（EUR），同时
    ``Preferences/version 6/selected_currency.xml`` 的 integers 为 7，
    游戏构建 27.1.0+2505117。

真实索引 7 → EUR 只对同一构建有效；其他构建必须重新校准（本模块不跨构建外推）。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .constants import CURRENCY_LABELS, CURRENCY_SYMBOLS, SUPPORTED_CURRENCIES, normalize_currency

MAPPING_VERIFIED = "VERIFIED_MAPPING"
MAPPING_UNVERIFIED = "UNVERIFIED_MAPPING"
MAPPING_UNKNOWN = "UNKNOWN_MAPPING"

#: 本次校准对应的真实游戏构建；其他构建必须单独校准。
CALIBRATED_BUILD = "27.1.0+2505117"


@dataclass(frozen=True, slots=True)
class IndexCalibration:
    index: int
    iso: str | None
    label: str | None
    symbol: str | None
    source: str
    method: str
    verification: str
    game_build: str | None
    observed_at: str
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


#: 内置的真实校准点。只包含有证据的条目；新增条目必须附带来源与时间。
BUILTIN_CALIBRATIONS: tuple[IndexCalibration, ...] = (
    IndexCalibration(
        index=7,
        iso="EUR",
        label=CURRENCY_LABELS["EUR"],
        symbol=CURRENCY_SYMBOLS["EUR"],
        source="user_confirmation",
        method=(
            "用户在 ScoutMind 会话中确认 FM27 当前显示货币为欧元；"
            "同时读取 selected_currency.xml=7"
        ),
        verification=MAPPING_VERIFIED,
        game_build=CALIBRATED_BUILD,
        observed_at="2026-12-03T10:58:00Z",
        evidence={
            "selected_currency_index": 7,
            "selected_currency_file": "Preferences/version 6/selected_currency.xml",
            "confirmation": "用户确认（2026-12-03）",
            "game_build": CALIBRATED_BUILD,
        },
    ),
    IndexCalibration(
        index=0,
        iso="GBP",
        label=CURRENCY_LABELS["GBP"],
        symbol=CURRENCY_SYMBOLS["GBP"],
        source="in_game_switch",
        method=(
            "用户在游戏内把显示货币从欧元切换为英镑并保存偏好；"
            "文件监测记录 selected_currency.xml 由 7 变为 0"
        ),
        verification=MAPPING_VERIFIED,
        game_build=CALIBRATED_BUILD,
        observed_at="2026-12-03T12:22:17Z",
        evidence={
            "before_index": 7,
            "after_index": 0,
            "change_observed_at": "2026-12-03T12:22:17Z",
            "selected_currency_file": "Preferences/version 6/selected_currency.xml",
            "confirmation": "用户确认切换后显示为英镑（2026-12-03）",
            "game_build": CALIBRATED_BUILD,
        },
    ),
)


@dataclass(frozen=True, slots=True)
class MappingResolution:
    """一次索引解析结果；``iso`` 只有在 VERIFIED 时才可直接应用。"""

    index: int
    iso: str | None
    verification: str
    status: str
    reason: str
    calibration: IndexCalibration | None = None

    @property
    def verified(self) -> bool:
        return self.verification == MAPPING_VERIFIED and self.iso in SUPPORTED_CURRENCIES

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "iso": self.iso,
            "verification": self.verification,
            "status": self.status,
            "reason": self.reason,
            "calibration": self.calibration.to_dict() if self.calibration else None,
        }


def _db_calibrations(db: Session | None) -> list[IndexCalibration]:
    if db is None:
        return []
    from ...models import CurrencyIndexCalibration

    rows = db.scalars(select(CurrencyIndexCalibration)).all()
    items: list[IndexCalibration] = []
    for row in rows:
        items.append(
            IndexCalibration(
                index=int(row.currency_index),
                iso=normalize_currency(row.iso_code),
                label=row.label,
                symbol=row.symbol,
                source=row.source,
                method=row.method,
                verification=row.verification,
                game_build=row.game_build,
                observed_at=row.observed_at.isoformat() if row.observed_at else "",
                evidence={"recorded": True},
            )
        )
    return items


def all_calibrations(db: Session | None = None) -> list[IndexCalibration]:
    """数据库条目优先（可覆盖内置条目），按 index 排序。"""
    merged: dict[tuple[str | None, int], IndexCalibration] = {
        (item.game_build, item.index): item for item in BUILTIN_CALIBRATIONS
    }
    for item in _db_calibrations(db):
        merged[(item.game_build, item.index)] = item
    return sorted(merged.values(), key=lambda item: (item.game_build or "", item.index))


def resolve_index(
    index: int | None,
    *,
    game_build: str | None = None,
    db: Session | None = None,
) -> MappingResolution:
    """解析索引；只有“构建匹配 + VERIFIED”才返回可用 ISO。

    构建未知时不套用任何映射（避免把其他版本的含义当成事实）。
    """
    if index is None:
        return MappingResolution(
            index=-1,
            iso=None,
            verification=MAPPING_UNKNOWN,
            status="NO_INDEX",
            reason="偏好文件中没有可用索引",
        )
    candidates = [
        item
        for item in all_calibrations(db)
        if item.index == index and item.verification == MAPPING_VERIFIED and item.iso
    ]
    if not game_build:
        if candidates:
            return MappingResolution(
                index=index,
                iso=None,
                verification=MAPPING_UNVERIFIED,
                status="BUILD_UNKNOWN",
                reason=(
                    "已有该索引的校准记录，但当前上下文没有存档构建；"
                    "为避免跨版本误用，暂不自动应用"
                ),
                calibration=candidates[0],
            )
        return MappingResolution(
            index=index,
            iso=None,
            verification=MAPPING_UNKNOWN,
            status="NO_CALIBRATION",
            reason="该索引没有任何可验证映射",
        )
    for item in candidates:
        if item.game_build == game_build or item.game_build is None:
            return MappingResolution(
                index=index,
                iso=item.iso,
                verification=MAPPING_VERIFIED,
                status="VERIFIED",
                reason="索引与游戏构建均有真实校准证据",
                calibration=item,
            )
    if candidates:
        return MappingResolution(
            index=index,
            iso=None,
            verification=MAPPING_UNVERIFIED,
            status="BUILD_MISMATCH",
            reason=(
                f"校准记录只适用于构建 {candidates[0].game_build}，"
                f"当前存档构建为 {game_build}；不得外推"
            ),
            calibration=candidates[0],
        )
    return MappingResolution(
        index=index,
        iso=None,
        verification=MAPPING_UNKNOWN,
        status="NO_CALIBRATION",
        reason="该索引没有任何可验证映射",
    )


def record_calibration(
    db: Session,
    *,
    index: int,
    iso: str,
    game_build: str | None,
    source: str,
    method: str,
    verification: str = MAPPING_VERIFIED,
    label: str | None = None,
    symbol: str | None = None,
    evidence: dict[str, Any] | None = None,
) -> IndexCalibration:
    """写入一条真实校准（人工/真实游戏观察）；幂等覆盖同构建同索引记录。"""
    from ...models import CurrencyIndexCalibration
    from ...utils import utcnow

    code = normalize_currency(iso)
    if code not in SUPPORTED_CURRENCIES:
        raise ValueError(f"不支持的 ISO 币种：{iso}")
    if verification not in (MAPPING_VERIFIED, MAPPING_UNVERIFIED):
        raise ValueError(f"非法校准级别：{verification}")
    row = db.scalar(
        select(CurrencyIndexCalibration).where(
            CurrencyIndexCalibration.currency_index == index,
            CurrencyIndexCalibration.game_build == game_build,
        )
    )
    if row is None:
        row = CurrencyIndexCalibration(currency_index=index, game_build=game_build)
        db.add(row)
    row.iso_code = code
    row.label = label or CURRENCY_LABELS.get(code)
    row.symbol = symbol or CURRENCY_SYMBOLS.get(code)
    row.source = source
    row.method = method
    row.verification = verification
    row.evidence_json = _json(evidence or {})
    row.observed_at = utcnow()
    db.flush()
    return IndexCalibration(
        index=index,
        iso=code,
        label=row.label,
        symbol=row.symbol,
        source=source,
        method=method,
        verification=verification,
        game_build=game_build,
        observed_at=row.observed_at.isoformat(),
        evidence=evidence or {},
    )


def _json(value: dict[str, Any]) -> str:
    import json

    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


__all__ = [
    "BUILTIN_CALIBRATIONS",
    "CALIBRATED_BUILD",
    "IndexCalibration",
    "MAPPING_UNKNOWN",
    "MAPPING_UNVERIFIED",
    "MAPPING_VERIFIED",
    "MappingResolution",
    "all_calibrations",
    "record_calibration",
    "resolve_index",
]
