"""视觉页面状态机：根据 OCR 文本判断当前界面，并生成页面指纹。"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Iterable

from .config import (
    COLUMN_HEADER_ANCHORS,
    SECTION_IN_ANCHORS,
    SECTION_OUT_ANCHORS,
    TRANSFER_PAGE_TITLE_ANCHORS,
)
from .models import OcrLine, PageDetection, PageType

_CJK_RE = re.compile(r"[\u3400-\u9fff]")
_SEASON_RE = re.compile(r"(20\d{2})\s*[/／]\s*(\d{2})")


def compact(text: str) -> str:
    """去掉 CJK 字符之间由 OCR 引入的空格，保留拉丁词之间的空格。"""

    if not text:
        return ""
    output: list[str] = []
    for index, char in enumerate(text):
        if char == " ":
            prev = text[index - 1] if index > 0 else ""
            nxt = text[index + 1] if index + 1 < len(text) else ""
            if _CJK_RE.match(prev) or _CJK_RE.match(nxt):
                continue
        output.append(char)
    return "".join(output).strip()


def normalize_text(lines: Iterable[OcrLine]) -> str:
    return "\n".join(compact(line.text) for line in lines if line.text and line.text.strip())


def _contains_any(text: str, anchors: Iterable[str]) -> str | None:
    lowered = text.lower()
    for anchor in anchors:
        if anchor.lower() in lowered:
            return anchor
    return None


def detect_season(lines: Iterable[OcrLine]) -> str | None:
    for line in lines:
        match = _SEASON_RE.search(compact(line.text))
        if match:
            return f"{match.group(1)}/{match.group(2)}"
    return None


def page_fingerprint(lines: Iterable[OcrLine]) -> str:
    """页面内容指纹：忽略页内时间/比分等易变数字，保留结构与赛季。"""

    tokens: list[str] = []
    for line in lines:
        text = compact(line.text)
        if not text:
            continue
        # 去掉纯数字与时间，减少同一页面重绘导致的指纹漂移。
        text = re.sub(r"\d{1,2}[:：]\d{2}", "#", text)
        tokens.append(f"{line.y // 10}:{text}")
    digest = hashlib.sha256("\n".join(tokens).encode("utf-8")).hexdigest()
    return digest[:32]


def has_transfer_columns(lines: Iterable[OcrLine]) -> bool:
    text = normalize_text(lines).lower()
    hits = 0
    for anchors in COLUMN_HEADER_ANCHORS.values():
        if any(anchor.lower() in text for anchor in anchors):
            hits += 1
    return hits >= 3


def has_transfer_title(lines: Iterable[OcrLine]) -> bool:
    text = normalize_text(lines).lower()
    return any(anchor.lower() in text for anchor in TRANSFER_PAGE_TITLE_ANCHORS)


def detect_sections(lines: Iterable[OcrLine]) -> list[tuple[str, int]]:
    """返回 [(方向, y)]，用于把表格切成转入/转出两块。"""

    sections: list[tuple[str, int]] = []
    for line in lines:
        text = compact(line.text).lower()
        if _contains_any(text, SECTION_IN_ANCHORS):
            sections.append(("in", line.y))
        elif _contains_any(text, SECTION_OUT_ANCHORS):
            sections.append(("out", line.y))
    return sections


def detect_page(lines: Iterable[OcrLine]) -> PageDetection:
    lines = list(lines)
    text = normalize_text(lines)
    reasons: list[str] = []
    anchors: list[str] = []
    season = detect_season(lines)

    if not text.strip():
        return PageDetection(PageType.UNKNOWN, 0.0, ["页面无文本"], [], season)

    title_hit = _contains_any(text, TRANSFER_PAGE_TITLE_ANCHORS)
    if title_hit:
        anchors.append(title_hit)
        reasons.append(f"命中转会页标题锚点：{title_hit}")

    columns = has_transfer_columns(lines)
    if columns:
        reasons.append("命中转会表格列头")

    if title_hit and columns:
        return PageDetection(PageType.TRANSFER_HISTORY, 0.95, reasons, anchors, season)
    if columns:
        return PageDetection(PageType.TRANSFER_LIST, 0.75, reasons, anchors, season)
    if title_hit:
        return PageDetection(PageType.TRANSFER_HISTORY, 0.6, reasons + ["缺少列头"], anchors, season)

    if _contains_any(text, ("经理中心", "manager", "收件箱", "inbox")):
        return PageDetection(PageType.MANAGER_HOME, 0.7, ["命中经理中心/收件箱锚点"], [], season)
    if _contains_any(text, ("没有可显示", "no transfers", "错误", "error")):
        return PageDetection(PageType.END_OF_LIST, 0.6, ["页面提示无可显示内容"], [], season)

    return PageDetection(PageType.UNKNOWN, 0.2, ["未命中任何已知页面锚点"], [], season)


def detect_end_of_list(lines: Iterable[OcrLine]) -> bool:
    text = normalize_text(lines)
    tokens = ("没有可显示", "没有更多", "no more", "no transfers", "end of list")
    return any(token in text.lower() for token in tokens)


def detect_window(season: str | None, lines: Iterable[OcrLine]) -> str | None:
    """根据页面文本推断转会窗口；无法确定时返回 ``None``。"""

    text = normalize_text(lines).lower()
    if any(token in text for token in ("夏季转会", "夏窗", "summer window", "夏季")):
        return "summer"
    if any(token in text for token in ("冬季转会", "冬窗", "winter window", "冬季")):
        return "winter"
    return None


__all__ = [
    "compact",
    "detect_end_of_list",
    "detect_page",
    "detect_season",
    "detect_sections",
    "detect_window",
    "has_transfer_columns",
    "has_transfer_title",
    "normalize_text",
    "page_fingerprint",
]
