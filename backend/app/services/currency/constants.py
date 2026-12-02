"""V4.5.4 全球统一货币系统的常量与状态口径。

三个概念必须始终分开：

* 原始货币：FM27 存档/导入数据里的真实金额与币种，永不改写；
* 显示货币：用户选择的展示币种，只影响界面；
* AI 标准化货币：学习与比较使用的基准金额，必须带汇率来源、日期与可信度。

未知一律显式标记，不允许默认 EUR/USD，也不允许用“今天汇率”换算历史交易。
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

#: 统一基准币种（AI 归一化目标币种）。基准本身不是任何存档的默认币种。
BASE_CURRENCY = "EUR"

#: 支持的显示/换算币种。新增币种只需扩展此元组与符号表。
SUPPORTED_CURRENCIES: tuple[str, ...] = (
    "EUR",
    "GBP",
    "USD",
    "CNY",
    "JPY",
    "KRW",
    "BRL",
    "ARS",
    "TRY",
    "CHF",
    "SEK",
    "NOK",
    "DKK",
    "PLN",
    "MXN",
    "CAD",
    "AUD",
    "INR",
)

CURRENCY_SYMBOLS: dict[str, str] = {
    "EUR": "€",
    "GBP": "£",
    "USD": "$",
    "CNY": "¥",
    "JPY": "¥",
    "KRW": "₩",
    "BRL": "R$",
    "ARS": "AR$",
    "TRY": "₺",
    "CHF": "CHF",
    "SEK": "kr",
    "NOK": "kr",
    "DKK": "kr",
    "PLN": "zł",
    "MXN": "MX$",
    "CAD": "C$",
    "AUD": "A$",
    "INR": "₹",
}

CURRENCY_LABELS: dict[str, str] = {
    "EUR": "欧元",
    "GBP": "英镑",
    "USD": "美元",
    "CNY": "人民币",
    "JPY": "日元",
    "KRW": "韩元",
    "BRL": "巴西雷亚尔",
    "ARS": "阿根廷比索",
    "TRY": "土耳其里拉",
    "CHF": "瑞士法郎",
    "SEK": "瑞典克朗",
    "NOK": "挪威克朗",
    "DKK": "丹麦克朗",
    "PLN": "波兰兹罗提",
    "MXN": "墨西哥比索",
    "CAD": "加拿大元",
    "AUD": "澳大利亚元",
    "INR": "印度卢比",
}

#: 原始金额精度：游戏金额以整单位为主，保留两位小数用于条款/百分比金额。
AMOUNT_QUANT = Decimal("0.01")
#: 汇率精度：保留 10 位小数，避免多次换算累计误差。
RATE_QUANT = Decimal("0.0000000001")
#: 超过该天数的汇率视为过期；仍然可用（离线），但必须提示。
STALE_AFTER_DAYS = 7

#: 金额换算状态。任何非 CONVERTED/SAME_CURRENCY 的状态都不产生新的数字。
CONVERSION_CONVERTED = "CONVERTED"
CONVERSION_SAME_CURRENCY = "SAME_CURRENCY"
CONVERSION_UNKNOWN_CURRENCY = "UNKNOWN_CURRENCY"
CONVERSION_RATE_UNAVAILABLE = "RATE_UNAVAILABLE"
CONVERSION_INVALID_AMOUNT = "INVALID_AMOUNT"

#: 数据可信等级（AI 学习/归一化必须使用同一套口径）。
TRUST_VERIFIED = "VERIFIED"
TRUST_PARTIALLY_VERIFIED = "PARTIALLY_VERIFIED"
TRUST_UNVERIFIED = "UNVERIFIED"
TRUST_PREDICTED = "PREDICTED"
TRUST_LEVELS = (
    TRUST_VERIFIED,
    TRUST_PARTIALLY_VERIFIED,
    TRUST_UNVERIFIED,
    TRUST_PREDICTED,
)

#: 存档货币识别状态。
SAVE_CURRENCY_CONFIRMED = "CONFIRMED"
SAVE_CURRENCY_DETECTED = "DETECTED"
SAVE_CURRENCY_CONFLICT = "CONFLICT"
SAVE_CURRENCY_UNKNOWN = "UNKNOWN"

#: 条款读取状态：没有记录不等于没有条款。
CLAUSE_READ_COMPLETE = "READ_COMPLETE"
CLAUSE_CONFIRMED_NONE = "CONFIRMED_NONE"
CLAUSE_TERMS_INACCESSIBLE = "TERMS_INACCESSIBLE"
CLAUSE_TERMS_PARTIAL = "TERMS_PARTIAL"
CLAUSE_TERMS_UNKNOWN = "TERMS_UNKNOWN"

#: 汇率来源标识。
RATE_SOURCE_ONLINE = "open.er-api.com"
RATE_SOURCE_MANUAL = "manual"
RATE_SOURCE_BUNDLED = "bundled_snapshot"


#: 常见别名 → ISO 代码；只做明确无歧义的映射。
CURRENCY_ALIASES = {"RMB": "CNY", "US$": "USD", "EURO": "EUR", "POUND": "GBP"}


def normalize_currency(value: str | None) -> str | None:
    """把币种代码规范为大写 ISO 形式；空值/非法值返回 ``None``（绝不猜测）。"""
    if not value:
        return None
    code = str(value).strip().upper()
    code = CURRENCY_ALIASES.get(code, code)
    return code if code.isalpha() and 2 <= len(code) <= 4 else None


def is_supported(code: str | None) -> bool:
    return code in SUPPORTED_CURRENCIES


def to_decimal(value: object) -> Decimal | None:
    """把金额/汇率转换为 Decimal；拒绝 bool、NaN、inf 与非数字字符串。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    try:
        parsed = Decimal(str(value).strip())
    except (ArithmeticError, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def quantize_amount(value: Decimal) -> Decimal:
    return value.quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP)


def quantize_rate(value: Decimal) -> Decimal:
    return value.quantize(RATE_QUANT, rounding=ROUND_HALF_UP)
