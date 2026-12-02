"""直采引擎的数据结构（与 SQLAlchemy 模型解耦，便于纯函数测试）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Any


class PageType(str, Enum):
    UNKNOWN = "UNKNOWN"
    MANAGER_HOME = "MANAGER_HOME"
    TRANSFER_HISTORY = "TRANSFER_HISTORY"
    TRANSFER_LIST = "TRANSFER_LIST"
    SEASON_SELECTOR = "SEASON_SELECTOR"
    END_OF_LIST = "END_OF_LIST"
    ERROR_POPUP = "ERROR_POPUP"


class VerificationStatus(str, Enum):
    """单行/整页的验证状态。"""

    VERIFIED = "VERIFIED"
    PARTIALLY_VERIFIED = "PARTIAL"
    LOW = "LOW"
    REJECTED = "REJECTED"


class Confidence(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    REJECTED = "REJECTED"


class RowStatus(str, Enum):
    COMPLETED = "completed"
    AGREED = "agreed"
    PENDING = "pending"
    CANCELLED = "cancelled"
    FAILED = "failed"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class OcrLine:
    """一行 OCR 文本及其像素包围盒（相对于截图左上角）。"""

    text: str
    x: int
    y: int
    width: int
    height: int

    @property
    def cx(self) -> float:
        return self.x + self.width / 2

    @property
    def cy(self) -> float:
        return self.y + self.height / 2

    def to_dict(self) -> dict[str, Any]:
        return {"text": self.text, "x": self.x, "y": self.y, "w": self.width, "h": self.height}


@dataclass(frozen=True)
class PageMeta:
    """当前页面上下文（赛季、窗口、作用域）。"""

    scope: str = "club"  # club / league / nation / global
    scope_ref: str | None = None
    season: str | None = None
    window: str | None = None  # summer / winter / other
    page_index: int = 0
    page_title: str | None = None


@dataclass
class PageDetection:
    page_type: PageType
    confidence: float
    reasons: list[str] = field(default_factory=list)
    anchors: list[str] = field(default_factory=list)
    season: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "page_type": self.page_type.value,
            "confidence": round(self.confidence, 3),
            "reasons": list(self.reasons),
            "anchors": list(self.anchors),
            "season": self.season,
        }


@dataclass
class ParsedTransferRow:
    """从一页 OCR 中解析出的单笔转会候选。"""

    player_name: str | None
    from_club_name: str | None
    to_club_name: str | None
    transfer_date: date | None
    player_uid: str | None = None
    from_club_uid: str | None = None
    to_club_uid: str | None = None
    identity_ambiguous: bool = False
    fee_raw: str | None = None
    fee_amount: float | None = None
    fee_currency: str | None = None
    potential_fee_raw: str | None = None
    potential_fee_amount: float | None = None
    transfer_type: str = "unknown"  # permanent / loan / free_transfer / ...
    status: str = "unknown"
    direction: str | None = None  # in / out
    season: str | None = None
    window: str | None = None
    row_index: int = 0
    raw_lines: list[dict[str, Any]] = field(default_factory=list)
    confidence: str = Confidence.LOW.value
    verification_status: str = VerificationStatus.LOW.value
    reasons: list[str] = field(default_factory=list)
    money_ambiguous: bool = False

    @property
    def identity_key(self) -> str:
        """自然键：球员 + 日期 + 双方 + 类型；日期缺失时显式标记。"""

        day = self.transfer_date.isoformat() if self.transfer_date else "unknown-date"
        return "|".join(
            [
                (self.player_name or "").strip().lower(),
                day,
                (self.from_club_name or "").strip().lower(),
                (self.to_club_name or "").strip().lower(),
                self.transfer_type,
            ]
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "player_name": self.player_name,
            "player_uid": self.player_uid,
            "from_club_name": self.from_club_name,
            "from_club_uid": self.from_club_uid,
            "to_club_name": self.to_club_name,
            "to_club_uid": self.to_club_uid,
            "identity_ambiguous": self.identity_ambiguous,
            "transfer_date": self.transfer_date.isoformat() if self.transfer_date else None,
            "fee_raw": self.fee_raw,
            "fee_amount": self.fee_amount,
            "fee_currency": self.fee_currency,
            "potential_fee_raw": self.potential_fee_raw,
            "potential_fee_amount": self.potential_fee_amount,
            "transfer_type": self.transfer_type,
            "status": self.status,
            "direction": self.direction,
            "season": self.season,
            "window": self.window,
            "row_index": self.row_index,
            "raw_lines": list(self.raw_lines),
            "confidence": self.confidence,
            "verification_status": self.verification_status,
            "reasons": list(self.reasons),
            "money_ambiguous": self.money_ambiguous,
        }


@dataclass
class CapturedPage:
    """一次页面采集的完整结果（含原始证据）。"""

    session_key: str
    page_key: str
    page_index: int
    screenshot_path: str | None
    screenshot_sha256: str | None
    page_fingerprint: str
    ocr_lines: list[OcrLine]
    ocr_text: str
    detection: PageDetection
    meta: PageMeta
    rows: list[ParsedTransferRow]
    captured_at: datetime
    parser_version: str
    status: str = "captured"
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_key": self.session_key,
            "page_key": self.page_key,
            "page_index": self.page_index,
            "screenshot_path": self.screenshot_path,
            "screenshot_sha256": self.screenshot_sha256,
            "page_fingerprint": self.page_fingerprint,
            "ocr_text": self.ocr_text,
            "ocr_lines": [line.to_dict() for line in self.ocr_lines],
            "detection": self.detection.to_dict(),
            "meta": {
                "scope": self.meta.scope,
                "scope_ref": self.meta.scope_ref,
                "season": self.meta.season,
                "window": self.meta.window,
                "page_index": self.meta.page_index,
                "page_title": self.meta.page_title,
            },
            "rows": [row.to_dict() for row in self.rows],
            "captured_at": self.captured_at.isoformat(),
            "parser_version": self.parser_version,
            "status": self.status,
            "notes": list(self.notes),
        }
