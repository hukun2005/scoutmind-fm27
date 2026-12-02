"""把转会页面的 OCR 行解析成结构化转会候选。

关键点：

* 列位置按页面宽度比例划分，不依赖固定像素；
* 同一行的多个单元格按 y 聚类，允许 ±22px 抖动；
* 金额文本可能被 OCR 粘连（``C5100万囤7400万）``），按“数字+单位”提取全部金额，
  第一个是基础费用，第二个是潜在附加费用；
* 解析失败的行保留原文并标记 ``REJECTED``，绝不猜测补齐。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Iterable

from .models import Confidence, OcrLine, PageMeta, ParsedTransferRow, VerificationStatus
from .money import parse_money, split_primary_and_potential
from .page_detector import compact, detect_sections

_DATE_RE = re.compile(r"(20\d{2})[年\-一—–．./／](\d{1,2})[月\-一—–．./／](\d{1,2})")
_AMOUNT_RE = re.compile(r"(\d+(?:[.．]\d+)?)\s*(十亿|百万|亿|万|千|[kKmMbB])")


@dataclass
class ColumnBands:
    date_max: float
    player_max: float
    club_max: float
    fee_min: float

    @classmethod
    def from_width(cls, width: int) -> "ColumnBands":
        width = max(width, 1)
        return cls(date_max=width * 0.09, player_max=width * 0.205, club_max=width * 0.33, fee_min=width * 0.55)

    def classify(self, line: OcrLine) -> str:
        if line.x >= self.fee_min:
            return "fee"
        if line.x >= self.club_max:
            return "stats"
        if line.x >= self.player_max:
            return "club"
        if line.x >= self.date_max:
            return "player"
        return "date"


def parse_transfer_date(text: str | None) -> date | None:
    if not text:
        return None
    cleaned = compact(text)
    match = _DATE_RE.search(cleaned)
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def normalize_person_name(text: str | None) -> str | None:
    if not text:
        return None
    cleaned = compact(text)
    cleaned = re.sub(r"[，,．.·•]", "·", cleaned)
    cleaned = re.sub(r"·+", "·", cleaned).strip("·")
    return cleaned or None


def _normalize_club(text: str | None) -> str | None:
    if not text:
        return None
    cleaned = compact(text)
    cleaned = re.sub(r"^[孬@0。．.\s]+", "", cleaned)
    return cleaned or None


def _fee_groups(text: str | None) -> list[str]:
    """提取金额片段（数字+单位），用于拆基础费用与潜在费用。"""

    if not text:
        return []
    cleaned = re.sub(r"\s+", "", text)
    groups: list[str] = []
    for match in _AMOUNT_RE.finditer(cleaned):
        start = max(0, match.start() - 2)
        prefix = cleaned[start : match.start()]
        symbol = ""
        for candidate in ("€", "£", "$", "C", "E"):
            if candidate in prefix[-2:]:
                symbol = candidate
                break
        groups.append(f"{symbol}{match.group(1)}{match.group(2)}")
    return groups


def _transfer_type(fee_text: str | None, from_club: str | None, to_club: str | None) -> tuple[str, str]:
    """交易类型必须有证据；金额列完全空白时返回 ``unknown``，不得默认永久转会。"""

    text = (fee_text or "").lower()
    clubs = f"{from_club or ''}{to_club or ''}"
    if "租借" in text or "loan" in text:
        return "loan", "loan"
    if any(token in text for token in ("自由", "免费", "博斯曼", "free", "bosman")):
        return "free_transfer", "free"
    if "解约" in text or "released" in text:
        return "release", "released"
    if "交换" in clubs or "swap" in text:
        return "swap", "unknown"
    if _AMOUNT_RE.search(re.sub(r"\s+", "", text or "")):
        return "permanent", "known"
    return "unknown", "unknown"


def _page_currency(lines: list[OcrLine]) -> str | None:
    """从整页文本推断币种（合计行通常保留了 €/£ 符号）。"""

    text = "".join(compact(line.text) for line in lines)
    for symbol, currency in (("€", "EUR"), ("£", "GBP"), ("$", "USD"), ("¥", "JPY")):
        if symbol in text:
            return currency
    return None


def _section_for(y: int, sections: list[tuple[str, int]]) -> str | None:
    direction = None
    for name, section_y in sections:
        if y >= section_y:
            direction = name
    return direction


def parse_transfer_page(
    lines: Iterable[OcrLine],
    *,
    page_width: int,
    meta: PageMeta,
    page_club_name: str | None = None,
    default_status: str = "completed",
) -> list[ParsedTransferRow]:
    """解析一页转会表格，返回候选行（是否入库由校验器决定）。"""

    lines = [line for line in lines if line.text and line.text.strip()]
    bands = ColumnBands.from_width(page_width)
    sections = detect_sections(lines)
    if not sections:
        # 没有分节标题时，整页当作一个作用域；方向未知，后续置信度会降低。
        sections = [("unknown", 0)]

    page_club = page_club_name or meta.scope_ref
    page_currency = _page_currency(lines)
    rows: list[ParsedTransferRow] = []
    index = 0

    # 以“日期单元格”为行锚点：日期是最稳定的列，费用/球员/俱乐部按 y 就近归并，
    # 避免 OCR 把费用行错位到相邻行。
    date_anchors: list[tuple[float, date, OcrLine]] = []
    for line in lines:
        if bands.classify(line) != "date":
            continue
        parsed = parse_transfer_date(compact(line.text))
        if parsed is not None:
            date_anchors.append((line.cy, parsed, line))
    if not date_anchors:
        return []
    date_anchors.sort(key=lambda item: item[0])

    cells_by_anchor: dict[int, dict[str, list[OcrLine]]] = {
        idx: {"date": [anchor[2]], "player": [], "club": [], "fee": [], "stats": []}
        for idx, anchor in enumerate(date_anchors)
    }
    for line in lines:
        if bands.classify(line) == "date":
            continue
        nearest = min(range(len(date_anchors)), key=lambda idx: abs(line.cy - date_anchors[idx][0]))
        if abs(line.cy - date_anchors[nearest][0]) > 30:
            continue
        cells_by_anchor[nearest][bands.classify(line)].append(line)

    for anchor_idx, (anchor_y, transfer_date, _anchor_line) in enumerate(date_anchors):
        cells = cells_by_anchor[anchor_idx]
        direction = _section_for(int(anchor_y), sections)
        player_text = "".join(compact(line.text) for line in cells["player"])
        club_text = "".join(compact(line.text) for line in cells["club"])
        fee_text = "".join(compact(line.text) for line in cells["fee"])

        player_name = normalize_person_name(player_text)
        club_name = _normalize_club(club_text)
        if not player_name and not fee_text:
            continue

        index += 1
        row = ParsedTransferRow(
            player_name=player_name,
            from_club_name=None,
            to_club_name=None,
            transfer_date=transfer_date,
            fee_raw=fee_text or None,
            season=meta.season,
            window=meta.window,
            direction=direction,
            row_index=index,
            raw_lines=[line.to_dict() for line in cells["date"] + cells["player"] + cells["club"] + cells["fee"]],
        )

        if direction == "in":
            row.to_club_name = page_club
            row.from_club_name = club_name
        elif direction == "out":
            row.from_club_name = page_club
            row.to_club_name = club_name
        else:
            row.from_club_name = None
            row.to_club_name = club_name

        # 金额：优先用括号拆分，拆不出来再用“数字+单位”提取。
        primary_raw, potential_raw = split_primary_and_potential(fee_text)
        if potential_raw is None:
            groups = _fee_groups(fee_text)
            if len(groups) >= 2:
                primary_raw, potential_raw = groups[0], groups[1]
            elif groups:
                primary_raw = groups[0]

        money = parse_money(primary_raw)
        row.fee_amount = money.amount
        row.fee_currency = money.currency
        row.fee_raw = primary_raw or fee_text or None
        row.money_ambiguous = money.ambiguous
        # OCR 常把 € 识别成 C：若本页合计/其他单元格明确是 €，用页面币种纠正并标记歧义。
        if page_currency and row.fee_amount is not None and (
            money.currency is None or money.ambiguous
        ):
            if money.currency != page_currency:
                row.money_ambiguous = True
                row.reasons.append(f"币种由页面上下文推断为 {page_currency}")
            row.fee_currency = page_currency
        elif money.currency is None:
            row.money_ambiguous = True
            if row.fee_amount is not None:
                row.reasons.append("未能确定币种")
        if potential_raw:
            potential = parse_money(potential_raw)
            row.potential_fee_raw = potential_raw
            row.potential_fee_amount = potential.amount

        row.transfer_type, kind = _transfer_type(fee_text, row.from_club_name, row.to_club_name)
        if kind == "loan":
            # 租借费与评分列容易混淆：租借行不保留金额，避免把评分当成费用。
            row.status = "completed"
            row.fee_amount = None
            row.fee_currency = None
            row.potential_fee_amount = None
            row.potential_fee_raw = None
        elif kind == "free":
            row.status = default_status
            row.fee_amount = 0.0
        elif kind == "unknown":
            row.status = default_status
            row.fee_amount = None
            row.fee_currency = None
        else:
            row.status = default_status

        _grade_row(row)
        rows.append(row)

    return rows


def _grade_row(row: ParsedTransferRow) -> None:
    """基于“关键字段是否齐全”给出置信度，而不是 OCR 自带分数。"""

    missing_core: list[str] = []
    if not row.player_name:
        missing_core.append("球员")
    if row.transfer_date is None:
        missing_core.append("日期")
    if not row.from_club_name and not row.to_club_name:
        missing_core.append("俱乐部")

    if "球员" in missing_core or "日期" in missing_core:
        row.confidence = Confidence.LOW.value
        row.verification_status = VerificationStatus.LOW.value
        row.reasons = [f"缺少核心字段：{'、'.join(missing_core)}"]
        return

    if row.transfer_type == "unknown":
        row.confidence = Confidence.MEDIUM.value
        row.verification_status = VerificationStatus.PARTIALLY_VERIFIED.value
        row.reasons.append("交易类型/费用列无有效证据，保留为候选")
        return

    if row.money_ambiguous:
        row.confidence = Confidence.MEDIUM.value
        row.verification_status = VerificationStatus.PARTIALLY_VERIFIED.value
        row.reasons.append("金额存在歧义")
        return

    if row.fee_amount is None and row.transfer_type not in {"loan", "free_transfer"}:
        row.confidence = Confidence.MEDIUM.value
        row.verification_status = VerificationStatus.PARTIALLY_VERIFIED.value
        row.reasons.append("未知/未披露金额，按 NULL 保存")
        return

    if not row.from_club_name or not row.to_club_name:
        row.confidence = Confidence.MEDIUM.value
        row.verification_status = VerificationStatus.PARTIALLY_VERIFIED.value
        row.reasons.append("单一俱乐部字段缺失")
        return

    row.confidence = Confidence.HIGH.value
    row.verification_status = VerificationStatus.VERIFIED.value
    row.reasons.append("关键字段齐全")


__all__ = [
    "ColumnBands",
    "normalize_person_name",
    "parse_transfer_date",
    "parse_transfer_page",
]
