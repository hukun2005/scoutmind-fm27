"""V4.4.0 转会窗口与全球市场覆盖。

规则：

* 窗口起止只能由**可信**游戏日期推导；``trusted_date()`` 为 None 时窗口日期保持 NULL，
  覆盖状态为 UNKNOWN，绝不用电脑系统日期假装是游戏内赛季。
* 不同国家窗口不一致时，保留原始交易日期并让窗口归属保持不确定；这里只提供默认参考区间。
* 覆盖不能只根据“已经读到的俱乐部”反推全球完整，未确认范围一律 PARTIAL/UNKNOWN。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Club, GlobalMarketCoverage, Transfer, TransferWindow
from ..utils import utcnow
from . import game_clock

WINDOW_SUMMER = "SUMMER"
WINDOW_WINTER = "WINTER"
WINDOW_UNKNOWN = "UNKNOWN"

COVERAGE_NOT_SCANNED = "NOT_SCANNED"
COVERAGE_SCANNING = "SCANNING"
COVERAGE_PARTIAL = "PARTIAL"
COVERAGE_COMPLETED = "COMPLETED"
COVERAGE_BLOCKED = "BLOCKED"
COVERAGE_UNSUPPORTED = "UNSUPPORTED"

SOURCE_DERIVED = "derived_game_date"
SOURCE_UNKNOWN = "unknown_no_trusted_date"


@dataclass(frozen=True)
class WindowSpec:
    season_id: str
    window_type: str
    start_date: date | None
    end_date: date | None
    source: str


def season_for_date(value: date) -> str:
    """足球赛季标签：7 月起算新赛季，例如 2026-08-01 → ``2026/27``。"""
    start = value.year if value.month >= 7 else value.year - 1
    return f"{start}/{str(start + 1)[-2:]}"


def _season_bounds(season_id: str) -> tuple[int, int] | None:
    digits = "".join(ch for ch in season_id[:4] if ch.isdigit())
    if not digits:
        return None
    start = int(digits)
    return start, start + 1


def _window_dates(season_id: str, window_type: str) -> tuple[date | None, date | None]:
    bounds = _season_bounds(season_id)
    if bounds is None:
        return None, None
    start_year, end_year = bounds
    if window_type == WINDOW_SUMMER:
        return date(start_year, 6, 1), date(start_year, 9, 1)
    if window_type == WINDOW_WINTER:
        return date(start_year + 1, 1, 1), date(start_year + 1, 2, 1)
    return None, None


def derive_recent_windows(game_date: date | None) -> list[WindowSpec]:
    """返回最近一个夏窗与最近一个冬窗；日期不可信时返回 UNKNOWN 规格。"""
    if game_date is None:
        return [
            WindowSpec("UNKNOWN", WINDOW_SUMMER, None, None, SOURCE_UNKNOWN),
            WindowSpec("UNKNOWN", WINDOW_WINTER, None, None, SOURCE_UNKNOWN),
        ]

    current_season = season_for_date(game_date)
    bounds = _season_bounds(current_season)
    assert bounds is not None
    start_year = bounds[0]

    # 最近夏窗：当年 9/2 之后为当前赛季夏窗，否则为上一赛季夏窗。
    if (game_date.month, game_date.day) >= (9, 2):
        summer_season = current_season
    else:
        summer_season = f"{start_year - 1}/{str(start_year)[-2:]}"

    # 最近冬窗：2/2 之后（含夏窗前）为上一自然年冬窗；1 月内为当前赛季冬窗。
    if game_date.month == 1:
        winter_season = current_season
    else:
        winter_season = summer_season

    specs: list[WindowSpec] = []
    for window_type, season_id in ((WINDOW_SUMMER, summer_season), (WINDOW_WINTER, winter_season)):
        start, end = _window_dates(season_id, window_type)
        specs.append(WindowSpec(season_id, window_type, start, end, SOURCE_DERIVED))
    return specs


def ensure_windows(session: Session, save_id: int, game_date: date | None) -> list[TransferWindow]:
    """按可信游戏日期创建/更新最近两个窗口，返回它们。"""
    clock = game_clock.resolve(session, save_id)
    effective_date = game_date if clock.is_verified else None
    windows: list[TransferWindow] = []
    for spec in derive_recent_windows(effective_date):
        window = session.scalar(
            select(TransferWindow).where(
                TransferWindow.fm_save_id == save_id,
                TransferWindow.season_id == spec.season_id,
                TransferWindow.window_type == spec.window_type,
            )
        )
        if window is None:
            window = TransferWindow(
                fm_save_id=save_id,
                season_id=spec.season_id,
                window_type=spec.window_type,
            )
            session.add(window)
        if spec.start_date is None:
            window.start_date = None
            window.end_date = None
            window.coverage_status = "UNKNOWN"
        else:
            window.start_date = spec.start_date
            window.end_date = spec.end_date
        window.source = spec.source
        window.anchor_game_date = effective_date
        window.evidence_json = (
            f'{{"game_date": "{effective_date.isoformat()}", "trust": "{clock.trust.value}"}}'
            if effective_date
            else f'{{"game_date": null, "trust": "{clock.trust.value}", "reason": "no verified game date"}}'
        )
        windows.append(window)
    session.flush()
    return windows


def _window_condition(window: TransferWindow):
    """窗口内交易的筛选条件：优先日期区间，其次赛季。"""
    if window.start_date and window.end_date:
        return Transfer.transfer_date.between(window.start_date, window.end_date)
    if window.season_id != "UNKNOWN":
        return Transfer.season == window.season_id
    return None


def _in_window_month(window: TransferWindow, value: date | None) -> bool:
    if value is None or window.start_date or window.season_id == "UNKNOWN":
        return True
    if window.window_type == WINDOW_SUMMER:
        return value.month in {6, 7, 8, 9}
    if window.window_type == WINDOW_WINTER:
        return value.month in {1, 2}
    return True


def window_transfer_counts(session: Session, save_id: int, window: TransferWindow) -> dict[str, int]:
    condition = _window_condition(window)
    base = select(Transfer).where(Transfer.fm_save_id == save_id)
    if condition is not None:
        base = base.where(condition)
    rows = [row for row in session.scalars(base).all() if _in_window_month(window, row.transfer_date)]
    discovered = len(rows)
    captured = sum(1 for row in rows if row.source and not row.source.startswith("synthetic"))
    verified = sum(
        1
        for row in rows
        if row.status == "completed" and (row.confidence is None or row.confidence >= 0.5)
    )
    failed = sum(1 for row in rows if row.status in {"unknown", "cancelled"} or not row.transfer_date)
    return {
        "discovered": discovered,
        "captured": captured,
        "verified": verified,
        "failed": failed,
    }


def recompute_coverage(session: Session, save_id: int, window: TransferWindow) -> dict[str, object]:
    """按国家/联赛/俱乐部聚合覆盖；不能推断的维度保持 PARTIAL。"""
    counts = window_transfer_counts(session, save_id, window)
    condition = _window_condition(window)
    stmt = (
        select(Club.nation, Club.league, Transfer.to_club_id, func.count())
        .outerjoin(Club, Club.id == Transfer.to_club_id)
        .where(Transfer.fm_save_id == save_id)
        .group_by(Club.nation, Club.league, Transfer.to_club_id)
    )
    if condition is not None:
        stmt = stmt.where(condition)
    groups = session.execute(stmt).all()

    now = utcnow()
    touched = 0
    for nation, league, club_id, count in groups:
        scope_key = f"{window.id}|{nation or '-'}|{league or '-'}|{club_id or '-'}"
        row = session.scalar(
            select(GlobalMarketCoverage).where(
                GlobalMarketCoverage.fm_save_id == save_id,
                GlobalMarketCoverage.scope_key == scope_key,
            )
        )
        if row is None:
            row = GlobalMarketCoverage(
                fm_save_id=save_id,
                scope_key=scope_key,
                season_id=window.season_id,
                transfer_window_id=window.id,
            )
            session.add(row)
        row.country_id = str(nation) if nation else None
        row.league_id = str(league) if league else None
        row.club_id = int(club_id) if club_id else None
        row.discovered_count = int(count)
        row.captured_count = int(count)
        row.verified_count = int(count)
        row.source = "transfer_history"
        row.last_scanned_at = now
        # 只有确实知道该俱乐部在窗口内被完整扫描时才能 COMPLETED；这里一律 PARTIAL。
        row.coverage_status = COVERAGE_PARTIAL if count else COVERAGE_NOT_SCANNED
        touched += 1

    window.coverage_status = COVERAGE_PARTIAL if counts["discovered"] else "UNKNOWN"
    window.last_scanned_at = now
    session.flush()
    return {"window_id": window.id, "scopes": touched, **counts}


def coverage_summary(session: Session, save_id: int) -> dict[str, object]:
    windows = session.scalars(
        select(TransferWindow)
        .where(TransferWindow.fm_save_id == save_id)
        .order_by(TransferWindow.season_id.desc(), TransferWindow.window_type)
    ).all()
    rows = session.scalars(
        select(GlobalMarketCoverage).where(GlobalMarketCoverage.fm_save_id == save_id)
    ).all()
    by_status: dict[str, int] = {}
    for row in rows:
        by_status[row.coverage_status] = by_status.get(row.coverage_status, 0) + 1
    return {
        "save_id": save_id,
        "windows": [
            {
                "id": window.id,
                "season_id": window.season_id,
                "window_type": window.window_type,
                "start_date": window.start_date.isoformat() if window.start_date else None,
                "end_date": window.end_date.isoformat() if window.end_date else None,
                "source": window.source,
                "coverage_status": window.coverage_status,
                "scan_status": window.scan_status,
                "last_scanned_at": window.last_scanned_at.isoformat() if window.last_scanned_at else None,
                "discovered": window_transfer_counts(session, save_id, window)["discovered"],
            }
            for window in windows
        ],
        "scopes": len(rows),
        "status_counts": by_status,
        "global_status": (
            COVERAGE_PARTIAL
            if any(row.coverage_status == COVERAGE_PARTIAL for row in rows)
            else "UNKNOWN"
        ),
        "note": "覆盖只统计已导入/已读取的真实交易；未确认范围不视为已完整扫描。",
    }
