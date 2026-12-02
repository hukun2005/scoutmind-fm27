"""V4.5.4 全球统一货币系统（Currency Engine）。

对外只暴露稳定入口：换算、汇率快照、显示偏好、存档货币识别。
"""

from .constants import (  # noqa: F401
    BASE_CURRENCY,
    CLAUSE_CONFIRMED_NONE,
    CLAUSE_READ_COMPLETE,
    CLAUSE_TERMS_INACCESSIBLE,
    CLAUSE_TERMS_PARTIAL,
    CLAUSE_TERMS_UNKNOWN,
    CONVERSION_CONVERTED,
    CONVERSION_INVALID_AMOUNT,
    CONVERSION_RATE_UNAVAILABLE,
    CONVERSION_SAME_CURRENCY,
    CONVERSION_UNKNOWN_CURRENCY,
    SAVE_CURRENCY_CONFIRMED,
    SAVE_CURRENCY_CONFLICT,
    SAVE_CURRENCY_DETECTED,
    SAVE_CURRENCY_UNKNOWN,
    SUPPORTED_CURRENCIES,
    TRUST_PARTIALLY_VERIFIED,
    TRUST_PREDICTED,
    TRUST_UNVERIFIED,
    TRUST_VERIFIED,
)
from .engine import (  # noqa: F401
    Conversion,
    conversion_payload,
    convert,
    get_display_preference,
    latest_snapshot,
    rates_summary,
    record_normalization,
    resolve_rate,
    set_display_preference,
    supported_catalog,
    upsert_snapshot,
)

__all__ = [
    "BASE_CURRENCY",
    "SUPPORTED_CURRENCIES",
    "Conversion",
    "convert",
    "rates_summary",
    "record_normalization",
    "conversion_payload",
    "supported_catalog",
]
