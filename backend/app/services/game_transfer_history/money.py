"""多语言 / 多币种转会费解析。

红线：

* **未披露 / 保密** → ``amount=None``，绝不写 0；
* **自由转会** → ``amount=0.0`` 且 ``kind='free'``（仅当来源明确）；
* **租借** → ``kind='loan'``，金额可为空；
* ``€146亿`` 这类丢失小数点的整数金额标记 ``ambiguous``，不得自动升格为已验证事实；
* 永远保留原始文本 ``raw``，标准化结果只是派生值。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

SYMBOL_CURRENCY = {
    "€": "EUR",
    "£": "GBP",
    "$": "USD",
    "¥": "JPY",
    "₩": "KRW",
    "₽": "RUB",
}
#: OCR 常把 ``£`` 识别成 ``C``/``E``；只有在缺失符号时才用这些模糊映射。
FUZZY_SYMBOL_CURRENCY = {"C": "GBP", "E": "EUR"}

CN_UNITS = {"千": 1_000.0, "万": 10_000.0, "百万": 1_000_000.0, "亿": 100_000_000.0, "十亿": 1_000_000_000.0}
EN_UNITS = {"k": 1_000.0, "m": 1_000_000.0, "b": 1_000_000_000.0}

UNDISCLOSED = ("未披露", "保密", "未公开", "未公布", "undisclosed", "unknown", "n/a", "—", "-")
FREE = ("自由转会", "免费转会", "免费", "博斯曼", "free", "bosman")
LOAN = ("租借", "loan", "借用")

_NUMBER_RE = re.compile(r"(\d[\d,，\s]*(?:[.．]\d+)?)")


@dataclass
class MoneyParse:
    amount: float | None
    currency: str | None
    raw: str | None
    kind: str = "unknown"  # known / undisclosed / free / loan / empty
    ambiguous: bool = False
    reasons: list[str] = field(default_factory=list)

    @property
    def is_known(self) -> bool:
        return self.kind == "known" and self.amount is not None


def _clean(text: str) -> str:
    # OCR 在 CJK 字符之间插入的空格会破坏金额与单位，直接去掉所有空白。
    return re.sub(r"\s+", "", text or "")


def _detect_currency(cleaned: str) -> tuple[str | None, bool]:
    for symbol, currency in SYMBOL_CURRENCY.items():
        if symbol in cleaned:
            return currency, False
    # 没有明确符号时，允许 OCR 的模糊符号映射，但标记为不稳定来源。
    for symbol, currency in FUZZY_SYMBOL_CURRENCY.items():
        if cleaned.startswith(symbol):
            return currency, True
    return None, False


def _apply_unit(value: float, unit: str | None) -> tuple[float, bool]:
    """返回 (数值, 是否可能存在小数点丢失)。"""

    if not unit:
        return value, False
    if unit in CN_UNITS:
        factor = CN_UNITS[unit]
        # ``€146亿`` 极可能是 ``€1.46亿`` 丢失小数点：整数部分 >= 10 且没有小数时标记可疑。
        suspicious = unit in {"亿", "十亿"} and value >= 10 and float(value).is_integer()
        return value * factor, suspicious
    factor = EN_UNITS.get(unit.lower())
    if factor:
        return value * factor, False
    return value, False


def parse_money(text: str | None) -> MoneyParse:
    """解析单个金额文本（不含括号内的附加条款）。"""

    if text is None:
        return MoneyParse(amount=None, currency=None, raw=None, kind="empty", reasons=["金额缺失"])
    raw = text.strip()
    cleaned = _clean(raw)
    if not cleaned:
        return MoneyParse(amount=None, currency=None, raw=raw, kind="empty", reasons=["金额为空"])

    lowered = cleaned.lower()
    currency, fuzzy = _detect_currency(cleaned)

    if any(token in lowered for token in UNDISCLOSED) and not any(ch.isdigit() for ch in cleaned):
        return MoneyParse(amount=None, currency=currency, raw=raw, kind="undisclosed", reasons=["来源标注未披露"])
    if any(token in lowered for token in FREE):
        return MoneyParse(amount=0.0, currency=currency, raw=raw, kind="free", reasons=["来源明确为自由转会"])
    if any(token in lowered for token in LOAN) and not any(ch.isdigit() for ch in cleaned):
        return MoneyParse(amount=None, currency=currency, raw=raw, kind="loan", reasons=["来源为租借，无固定转会费"])

    number_match = _NUMBER_RE.search(cleaned)
    if number_match is None:
        return MoneyParse(amount=None, currency=currency, raw=raw, kind="unknown", reasons=["无法识别数字"])

    number_text = number_match.group(1).replace("，", ",").replace(",", "").replace("．", ".")
    try:
        value = float(number_text)
    except ValueError:
        return MoneyParse(amount=None, currency=currency, raw=raw, kind="unknown", reasons=["数字格式异常"])

    tail = cleaned[number_match.end():]
    unit = None
    for candidate in ("十亿", "百万", "亿", "万", "千"):
        if candidate in tail:
            unit = candidate
            break
    if unit is None and tail:
        # 英文后缀通常紧贴数字，如 10.5m / 500K
        suffix = re.match(r"([kKmMbB])", tail)
        if suffix:
            unit = suffix.group(1)

    if unit is None and currency is None:
        # 费用列里孤立的数字（例如误识别到的黄牌 0、评分 6.46）不是金额。
        return MoneyParse(
            amount=None,
            currency=None,
            raw=raw,
            kind="unknown",
            ambiguous=True,
            reasons=["金额缺少币种与单位，按未知处理"],
        )

    amount, suspicious = _apply_unit(value, unit)
    reasons: list[str] = []
    ambiguous = False
    if suspicious:
        ambiguous = True
        reasons.append("金额单位疑似丢失小数点，需人工/二次来源核对")
    if currency is None:
        ambiguous = True
        reasons.append("未识别到币种符号")
    if fuzzy:
        ambiguous = True
        reasons.append(f"币种符号由 OCR 模糊映射得到（{currency}）")

    return MoneyParse(
        amount=amount,
        currency=currency,
        raw=raw,
        kind="known",
        ambiguous=ambiguous,
        reasons=reasons,
    )


def split_primary_and_potential(text: str | None) -> tuple[str | None, str | None]:
    """把 ``€6100万(€7400万)`` 拆成基础费用与潜在费用。"""

    if not text:
        return None, None
    cleaned = _clean(text)
    match = re.match(r"^(.*?)[（(](.*?)[)）]\s*$", cleaned)
    if match:
        return match.group(1) or None, match.group(2) or None
    return cleaned or None, None


__all__ = ["MoneyParse", "parse_money", "split_primary_and_potential"]
