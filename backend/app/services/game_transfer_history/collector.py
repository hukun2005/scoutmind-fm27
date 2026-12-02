"""采集编排器：截图 → OCR → 页面识别 → 行解析 → 校验 → 落库。

典型用法（桌面 Agent 托管）：

```python
collector = GameTransferHistoryCollector(config, ocr=WindowsOcrEngine(), db=db, save=save)
page = collector.capture_current_page(page_index=0)
collector.run_pages(advance=lambda: navigator.next_page())
```

所有页面采集都是幂等的：检查点命中同一页键时跳过导入；用户切走窗口时抛出
:class:`UserActivityPause`，由宿主暂停而不是强行抢占输入。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from sqlalchemy.orm import Session

from ...models import FmSave
from . import PARSER_VERSION
from .capture import (
    GameWindow,
    capture_window,
    find_game_window,
    save_screenshot,
    screenshot_sha256,
    setup_dpi_awareness,
    user_activity_detected,
    wait_for_stable_window,
)
from .checkpoint import CheckpointStore, page_key
from .config import MAX_EMPTY_PAGES, artifact_root
from .discovery import DiscoveryReport, default_discovery_report
from .import_coordinator import ensure_session, import_page_rows, persist_page
from .models import CapturedPage, OcrLine, PageMeta
from .ocr import OcrEngine, dedupe_lines, lines_to_text
from .page_detector import (
    detect_end_of_list,
    detect_page,
    detect_season,
    detect_window,
    page_fingerprint,
)
from .row_parser import parse_transfer_page
from .safety import Action, SafetyGate, SafetyViolation
from .validator import attach_identity


class UserActivityPause(RuntimeError):
    """用户正在操作游戏/其他窗口，必须暂停采集。"""


class PageCaptureError(RuntimeError):
    """页面无法识别或截图失败。"""


@dataclass
class CollectorConfig:
    save_id: int | None = None
    session_key: str = "default"
    scope: str = "club"
    scope_ref: str | None = None
    season: str | None = None
    window: str | None = None
    page_width: int = 2560
    default_status: str = "completed"
    artifact_dir: Path | None = None
    parser_version: str = PARSER_VERSION
    game_build: str | None = None


@dataclass
class CollectorResult:
    pages: list[CapturedPage] = field(default_factory=list)
    pages_skipped: int = 0
    pages_failed: int = 0
    rows_total: int = 0
    rows_verified: int = 0
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "pages_captured": len(self.pages),
            "pages_skipped": self.pages_skipped,
            "pages_failed": self.pages_failed,
            "rows_total": self.rows_total,
            "rows_verified": self.rows_verified,
            "notes": list(self.notes),
        }


class GameTransferHistoryCollector:
    def __init__(
        self,
        config: CollectorConfig,
        *,
        ocr: OcrEngine,
        checkpoint: CheckpointStore,
        db: Session | None = None,
        save: FmSave | None = None,
        safety: SafetyGate | None = None,
    ) -> None:
        self.config = config
        self.ocr = ocr
        self.checkpoint = checkpoint
        self.db = db
        self.save = save
        self.safety = safety or SafetyGate()
        self.artifact_dir = artifact_root(config.artifact_dir)
        self._session_row = None

    # ------------------------------------------------------------------ 页面采集
    def capture_current_page(
        self,
        *,
        page_index: int,
        image: Any = None,
        window: GameWindow | None = None,
        allow_user_busy: bool = False,
    ) -> CapturedPage:
        self.safety.require(Action.CAPTURE)
        if not allow_user_busy and user_activity_detected(window):
            raise UserActivityPause("用户正在操作其他窗口，采集暂停")

        target = window or wait_for_stable_window(timeout=3.0) or find_game_window()
        if target is None and image is None:
            raise PageCaptureError("未发现 FM27 游戏窗口")

        if image is None:
            image = capture_window(target)
        shot_hash = screenshot_sha256(image)

        timestamp = datetime.now(timezone.utc)
        stem = f"{self.config.session_key}-{page_index:04d}-{shot_hash[:10]}"
        screenshot_path = save_screenshot(image, str(self.artifact_dir / f"{stem}.png"))

        lines = dedupe_lines(self.ocr.recognize(image))
        detection = detect_page(lines)
        fingerprint = page_fingerprint(lines)
        season = self.config.season or detection.season or detect_season(lines)
        window_kind = self.config.window or detect_window(season, lines)
        meta = PageMeta(
            scope=self.config.scope,
            scope_ref=self.config.scope_ref,
            season=season,
            window=window_kind,
            page_index=page_index,
            page_title=self._page_title(lines),
        )

        if detection.page_type.value not in {"TRANSFER_HISTORY", "TRANSFER_LIST"}:
            self.safety.record_unknown_ui(f"未识别的页面：{detection.page_type.value}")
            raise PageCaptureError(f"当前页面不是转会历史页（{detection.page_type.value}）")

        rows = parse_transfer_page(
            lines,
            page_width=self.config.page_width,
            meta=meta,
            page_club_name=self.config.scope_ref,
            default_status=self.config.default_status,
        )
        if self.db is not None and self.save is not None:
            attach_identity(self.db, self.save.id, rows)

        key = page_key(
            self.config.session_key,
            season=season,
            window=window_kind,
            scope=self.config.scope,
            page_index=page_index,
            fingerprint=fingerprint,
        )
        captured = CapturedPage(
            session_key=self.config.session_key,
            page_key=key,
            page_index=page_index,
            screenshot_path=screenshot_path,
            screenshot_sha256=shot_hash,
            page_fingerprint=fingerprint,
            ocr_lines=lines,
            ocr_text=lines_to_text(lines),
            detection=detection,
            meta=meta,
            rows=rows,
            captured_at=timestamp,
            parser_version=self.config.parser_version,
            status="captured",
        )

        if self.checkpoint.is_page_done(key):
            captured.status = "duplicate"
            self.checkpoint.mark_page(key, "done", rows=len(rows), duplicate=True)
            return captured

        self.checkpoint.mark_page(key, "capturing", rows=len(rows))

        if self.db is not None and self.save is not None:
            session = self._ensure_session()
            persist_page(self.db, save=self.save, session=session, captured=captured)
            import_page_rows(self.db, save=self.save, captured=captured)

        self.checkpoint.mark_page(key, "done", rows=len(rows), screenshot=screenshot_path)
        return captured

    # ------------------------------------------------------------------ 连续采集
    def run_pages(
        self,
        *,
        advance: Callable[[], bool] | None = None,
        max_pages: int = 200,
        start_index: int = 0,
    ) -> CollectorResult:
        result = CollectorResult()
        empty_streak = 0
        index = start_index
        while index < max_pages:
            try:
                page = self.capture_current_page(page_index=index)
            except UserActivityPause as exc:
                result.notes.append(f"暂停：{exc}")
                break
            except PageCaptureError as exc:
                result.pages_failed += 1
                result.notes.append(f"第 {index} 页失败：{exc}")
                break

            if page.status == "duplicate":
                result.pages_skipped += 1
            else:
                result.pages.append(page)
                result.rows_total += len(page.rows)
                result.rows_verified += sum(
                    1 for row in page.rows if row.verification_status == "VERIFIED"
                )

            if detect_end_of_list(page.ocr_lines) or not page.rows:
                empty_streak += 1
                if empty_streak >= MAX_EMPTY_PAGES:
                    result.notes.append("连续空白页达到上限，判定列表末尾")
                    break
            else:
                empty_streak = 0

            if advance is None:
                break
            self.safety.require(Action.NEXT_PAGE)
            if not advance():
                result.notes.append("翻页失败或已到最后一页")
                break
            index += 1

        if self.db is not None and self.save is not None:
            self.db.flush()
        return result

    # ------------------------------------------------------------------ 发现报告
    def discovery_report(self) -> DiscoveryReport:
        window = find_game_window()
        return default_discovery_report(
            game_version=self.config.game_build,
            window_title=window.title if window else None,
        )

    # ------------------------------------------------------------------ 内部
    def _ensure_session(self):
        if self._session_row is None:
            self._session_row = ensure_session(
                self.db,
                save=self.save,
                session_key=self.config.session_key,
                parser_version=self.config.parser_version,
                scope=self.config.scope,
                scope_ref=self.config.scope_ref,
                season=self.config.season,
                window=self.config.window,
                game_date=getattr(self.save, "game_date", None),
                game_build=self.config.game_build,
            )
        return self._session_row

    @staticmethod
    def _page_title(lines: Iterable[OcrLine]) -> str | None:
        for line in lines:
            text = line.text.strip()
            if "转会历史" in text or "transfer history" in text.lower():
                return text
        return None


def capture_page_from_image(
    image: Any,
    *,
    config: CollectorConfig,
    ocr: OcrEngine,
    checkpoint: CheckpointStore,
    page_index: int = 0,
    db: Session | None = None,
    save: FmSave | None = None,
) -> CapturedPage:
    """离线模式：对已有截图执行同样的识别/解析/落库流程（用于真实回放）。"""

    collector = GameTransferHistoryCollector(
        config, ocr=ocr, checkpoint=checkpoint, db=db, save=save
    )
    return collector.capture_current_page(page_index=page_index, image=image, allow_user_busy=True)


def setup_runtime() -> None:
    setup_dpi_awareness()


__all__ = [
    "CollectorConfig",
    "CollectorResult",
    "GameTransferHistoryCollector",
    "PageCaptureError",
    "UserActivityPause",
    "capture_page_from_image",
    "setup_runtime",
]
