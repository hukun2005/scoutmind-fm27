"""全球覆盖率统计。

分母必须来自**实际发现**的可访问项（国家/联赛/俱乐部/赛季/页面），不能人为设定。
没有全球页面时，用俱乐部/联赛枚举结果作为分母，并明确标注 ``global_list_supported=False``。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...models import (
    GameTransferCapturePage,
    GameTransferCaptureRow,
    GameTransferCaptureSession,
)


def _count(db: Session, statement) -> int:
    return int(db.scalar(statement) or 0)


def compute_coverage(
    db: Session,
    save_id: int,
    *,
    discovered: dict[str, Any] | None = None,
    checkpoint_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    sessions = list(
        db.scalars(
            select(GameTransferCaptureSession).where(GameTransferCaptureSession.fm_save_id == save_id)
        )
    )
    pages_total = _count(
        db,
        select(func.count(GameTransferCapturePage.id)).where(GameTransferCapturePage.fm_save_id == save_id),
    )
    rows_total = _count(
        db,
        select(func.count(GameTransferCaptureRow.id)).where(GameTransferCaptureRow.fm_save_id == save_id),
    )
    unique_rows = _count(
        db,
        select(func.count(func.distinct(GameTransferCaptureRow.dedupe_key))).where(
            GameTransferCaptureRow.fm_save_id == save_id
        ),
    )
    by_status = {
        status: _count(
            db,
            select(func.count(GameTransferCaptureRow.id)).where(
                GameTransferCaptureRow.fm_save_id == save_id,
                GameTransferCaptureRow.verification_status == status,
            ),
        )
        for status in ("VERIFIED", "PARTIAL", "LOW", "REJECTED")
    }
    by_season = dict(
        db.execute(
            select(GameTransferCaptureRow.season, func.count(GameTransferCaptureRow.id))
            .where(GameTransferCaptureRow.fm_save_id == save_id)
            .group_by(GameTransferCaptureRow.season)
        ).all()
    )
    by_window = dict(
        db.execute(
            select(GameTransferCaptureRow.window, func.count(GameTransferCaptureRow.id))
            .where(GameTransferCaptureRow.fm_save_id == save_id)
            .group_by(GameTransferCaptureRow.window)
        ).all()
    )

    discovered = discovered or {}
    discovered_items = discovered.get("items", {})
    scanned_items = discovered.get("scanned", {})

    def ratio(scanned: int, found: int) -> float | None:
        return round(scanned / found, 4) if found else None

    coverage = {
        "save_id": save_id,
        "global_list_supported": bool(discovered.get("global_list_supported", False)),
        "sessions": len(sessions),
        "sessions_open": sum(1 for session in sessions if session.status == "open"),
        "sessions_completed": sum(1 for session in sessions if session.status == "completed"),
        "pages_total": pages_total,
        "rows_total": rows_total,
        "rows_unique": unique_rows,
        "rows_by_status": by_status,
        "rows_by_season": {str(key): value for key, value in by_season.items()},
        "rows_by_window": {str(key): value for key, value in by_window.items()},
        "discovered": discovered_items,
        "scanned": scanned_items,
        "coverage": {
            "countries": ratio(scanned_items.get("countries", 0), discovered_items.get("countries", 0)),
            "leagues": ratio(scanned_items.get("leagues", 0), discovered_items.get("leagues", 0)),
            "clubs": ratio(scanned_items.get("clubs", 0), discovered_items.get("clubs", 0)),
            "seasons": ratio(scanned_items.get("seasons", 0), discovered_items.get("seasons", 0)),
            "pages": ratio(scanned_items.get("pages", pages_total), discovered_items.get("pages", pages_total)),
        },
        "checkpoint": checkpoint_summary or {},
        "failures": {
            "pages_failed": sum(int(session.pages_failed or 0) for session in sessions),
            "unfinished_sessions": sum(1 for session in sessions if session.status not in {"completed"}),
        },
    }
    return coverage


__all__ = ["compute_coverage"]
