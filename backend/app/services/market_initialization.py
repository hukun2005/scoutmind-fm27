"""V4.4.0 新存档市场初始化。

一次「开始市场学习」依次完成：

1. 读取当前存档身份与可信游戏日期；
2. 推导最近一个夏窗/冬窗（``transfer_windows``）；
3. 通过可用来源采集历史交易（当前只有 CSV/JSON 导入是真实可用来源）；
4. 记录全球覆盖（``global_market_coverage``）；
5. 生成初始市场知识（复用 ``market_knowledge``）；
6. 同步结构化条款（``transfer_clauses``）。

真实数据源边界必须如实记录：Deal Table / 存档解析 / 界面 OCR 目前均为 BLOCKED 或
UNSUPPORTED，不能因为导入文件存在就宣称「全球完整采集」。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import FmSave, TransferLearningSession
from ..utils import utcnow
from . import (
    game_clock,
    market_coverage,
    market_knowledge,
    transfer_clauses,
    transfer_windows,
)

SOURCE_AVAILABLE = "AVAILABLE"
SOURCE_PARTIAL = "PARTIAL"
SOURCE_BLOCKED = "BLOCKED"
SOURCE_UNSUPPORTED = "UNSUPPORTED"

_POSITION_GROUPS = ("GK", "DF", "MF", "FW")


@dataclass(frozen=True)
class SourceCapability:
    key: str
    label: str
    status: str
    supports_history: bool
    reason: str

    def payload(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "status": self.status,
            "supports_history": self.supports_history,
            "reason": self.reason,
        }


def source_capabilities() -> list[SourceCapability]:
    """当前实现能提供的历史交易来源能力（由真实读取结果决定）。"""
    return [
        SourceCapability(
            "csv_json_import",
            "CSV / JSON 历史转会导入",
            SOURCE_AVAILABLE,
            True,
            "用户提供或导出的历史交易文件；按来源记录号与多字段去重。",
        ),
        SourceCapability(
            "deal_table",
            "LiveReader Deal Table",
            SOURCE_BLOCKED,
            False,
            "FM27.1 Deal Table LAYOUT_UNSUPPORTED，身份匹配 0，不能产出真实历史交易。",
        ),
        SourceCapability(
            "save_parse",
            "FM27 存档解析",
            SOURCE_BLOCKED,
            False,
            "存档容器/压缩与交易结构尚未完成字段级验证，不作为生产数据源。",
        ),
        SourceCapability(
            "screen_capture",
            "游戏界面 OCR 采集",
            SOURCE_UNSUPPORTED,
            False,
            "尚未实现转会历史页面 OCR 管道；不得用整屏日期或猜测金额替代。",
        ),
    ]


def _learning_session(session: Session, save_id: int) -> TransferLearningSession:
    row = session.scalar(
        select(TransferLearningSession).where(TransferLearningSession.fm_save_id == save_id)
    )
    if row is None:
        row = TransferLearningSession(fm_save_id=save_id)
        session.add(row)
        session.flush()
    return row


def market_learning_status(session: Session, save_id: int) -> dict[str, Any]:
    """前端「市场学习状态」所需数据：窗口、覆盖、条款、最近学习时间。"""
    clock = game_clock.resolve(session, save_id)
    coverage = transfer_windows.coverage_summary(session, save_id)
    clause_counts = transfer_clauses.clause_counts(session, save_id)
    session_row = session.scalar(
        select(TransferLearningSession).where(TransferLearningSession.fm_save_id == save_id)
    )
    evidence = market_coverage.breakdown(session, save_id)
    return {
        "save_id": save_id,
        "game_date": clock.to_meta(),
        "windows": coverage["windows"],
        "coverage": coverage,
        "transfers": {
            **evidence.payload(),
            "clauses": clause_counts["total"],
            "clause_by_type": clause_counts["by_type"],
        },
        "last_learning_at": session_row.last_learning_at.isoformat() if session_row and session_row.last_learning_at else None,
        "initialized": bool(coverage["windows"]),
        "sources": [cap.payload() for cap in source_capabilities()],
        "global_complete": False,
        "note": "全球范围数据取决于已导入的真实交易；CSV 导入不计入自动采集覆盖率。",
    }


def initialize_market(
    session: Session,
    save_id: int,
    *,
    resume: bool = False,
    cancel_cb: Callable[[], bool] | None = None,
    progress_cb: Callable[[str, int, int], None] | None = None,
) -> dict[str, Any]:
    """执行一次可重复、幂等的市场初始化。

    ``resume=True`` 时不会删除既有窗口/覆盖，只增量重算；任何一步失败都返回具体状态，
    不把 BLOCKED 写成完成。
    """
    save = session.get(FmSave, save_id)
    if save is None:
        raise ValueError(f"save {save_id} not found")

    clock = game_clock.resolve(session, save_id)
    steps: list[dict[str, Any]] = []

    def report(step: str, status: str, detail: str | None = None) -> None:
        steps.append({"step": step, "status": status, "detail": detail})

    def cancelled() -> bool:
        return bool(cancel_cb and cancel_cb())

    # 1. 存档身份与游戏日期
    report(
        "identify_save",
        "OK",
        f"{save.name} / build {save.game_build or 'unknown'} / trust {clock.trust.value}",
    )
    if progress_cb:
        progress_cb("identify_save", 1, 6)
    if cancelled():
        return {"status": "CANCELLED", "steps": steps}

    # 2. 窗口：只推导最近一个已结束的夏窗/冬窗，并区分 HISTORICAL/OPEN/UPCOMING。
    game_date: date | None = clock.game_date if clock.is_verified else None
    windows = transfer_windows.ensure_windows(
        session, save_id, game_date, include_open=False
    )
    window_states = [
        {
            "season_id": window.season_id,
            "window_type": window.window_type,
            "start_date": window.start_date.isoformat() if window.start_date else None,
            "end_date": window.end_date.isoformat() if window.end_date else None,
            "window_status": (
                transfer_windows.classify_window(window.start_date, window.end_date, game_date)
                if window.start_date
                else transfer_windows.WINDOW_DATE_UNKNOWN
            ),
            "scan_status": window.scan_status,
        }
        for window in windows
    ]
    report(
        "derive_windows",
        "OK" if game_date else "PARTIAL",
        f"{len(windows)} 个窗口；游戏日期{'可信' if game_date else '不可信，窗口日期保持 NULL'}",
    )
    if progress_cb:
        progress_cb("derive_windows", 2, 6)

    # 3. 采集 / 覆盖：状态由证据推导，存在交易不等于 COMPLETED。
    coverage_rows: list[dict[str, Any]] = []
    auto_available = any(cap.supports_history for cap in source_capabilities() if cap.key != "csv_json_import")
    try:
        for window in windows:
            if cancelled():
                market_coverage.transition_scan_state(window, market_coverage.SCAN_CANCELLED)
                session.flush()
                return {"status": "CANCELLED", "steps": steps, "windows": window_states}
            market_coverage.transition_scan_state(window, market_coverage.SCAN_QUEUED)
            market_coverage.transition_scan_state(window, market_coverage.SCAN_SCANNING)
            counts = transfer_windows.recompute_coverage(session, save_id, window)
            stats = market_coverage.CoverageBreakdown(
                discovered=counts["discovered"],
                captured=counts["captured"],
                verified=counts["verified"],
                failed=counts["failed"],
                unsupported=counts["unsupported"],
                review_required=counts["review_required"],
                imported=counts["imported"],
                auto_captured=counts["auto_captured"],
                auto_verified=int(counts.get("auto_verified") or 0),
            )
            target, reason = market_coverage.derive_scan_state(
                stats,
                auto_source_available=auto_available,
                auto_source_complete=False,
            )
            market_coverage.transition_scan_state(window, target)
            counts["scan_status"] = target
            counts["scan_reason"] = reason
            coverage_rows.append(counts)
    except Exception:
        for window in windows:
            if window.scan_status in {
                market_coverage.SCAN_QUEUED,
                market_coverage.SCAN_SCANNING,
                market_coverage.SCAN_NOT_STARTED,
            }:
                market_coverage.transition_scan_state(window, market_coverage.SCAN_FAILED)
        session.flush()
        raise
    report(
        "scan_history",
        "PARTIAL" if any(row["captured"] for row in coverage_rows) else "BLOCKED",
        f"共 {sum(row['captured'] for row in coverage_rows)} 条窗口内可用交易；"
        f"自动采集覆盖 {sum(row['auto_captured'] for row in coverage_rows)} 条",
    )
    if progress_cb:
        progress_cb("scan_history", 3, 6)

    # 4. 条款
    clause_result = transfer_clauses.sync_from_components(session, save_id)
    report("sync_clauses", "OK", f"同步条款 {clause_result['created']} 条")
    if progress_cb:
        progress_cb("sync_clauses", 4, 6)

    # 5. 初始市场知识（复用 market_knowledge，带样本量与置信度）
    season = None
    if game_date is not None:
        season = transfer_windows.season_for_date(game_date)
    knowledge: dict[str, Any] = {"all": market_knowledge.market_baseline(session, save_id, {"season": season})}
    for group in _POSITION_GROUPS:
        knowledge[group] = market_knowledge.market_baseline(
            session, save_id, {"season": season, "position_group": group}
        )
    sample = knowledge["all"]["sample_size"]
    report(
        "build_knowledge",
        "OK" if sample else "PARTIAL",
        f"总体样本 {sample}，置信度 {knowledge['all']['confidence']}",
    )
    if progress_cb:
        progress_cb("build_knowledge", 5, 6)

    # 6. 更新学习会话
    session_row = _learning_session(session, save_id)
    session_row.last_learning_at = utcnow()
    session_row.learning_cycles = int(session_row.learning_cycles or 0) + 1
    session_row.last_error = None
    session.commit()

    if progress_cb:
        progress_cb("finalize", 6, 6)

    real_global = False  # 没有任何来源能证明全球完整采集。
    evidence = market_coverage.breakdown(session, save_id)
    overall = "PARTIAL" if sample or evidence.captured else "BLOCKED"
    return {
        "status": overall,
        "save_id": save_id,
        "save_name": save.name,
        "game_date": clock.payload(),
        "windows": [
            {
                "id": window.id,
                "season_id": window.season_id,
                "window_type": window.window_type,
                "start_date": window.start_date.isoformat() if window.start_date else None,
                "end_date": window.end_date.isoformat() if window.end_date else None,
                "coverage_status": window.coverage_status,
                "scan_status": window.scan_status,
                "scan_reason": market_coverage.invalid_scan_state_reason(window.scan_status),
                "window_status": (
                    transfer_windows.classify_window(window.start_date, window.end_date, game_date)
                    if window.start_date
                    else transfer_windows.WINDOW_DATE_UNKNOWN
                ),
            }
            for window in windows
        ],
        "coverage": coverage_rows,
        "evidence": evidence.payload(),
        "clauses": clause_result,
        "knowledge": knowledge,
        "sources": [cap.payload() for cap in source_capabilities()],
        "global_complete": real_global,
        "steps": steps,
        "warnings": [
            "Deal Table / 存档解析 / 界面 OCR 当前无法提供真实历史交易，全球覆盖不能标记 COMPLETED。",
            "CSV/JSON 导入只算 IMPORTED，不计入自动采集覆盖率。",
            "未提供 CSV/JSON 导入文件时，市场知识只能基于存档内已有交易记录。",
        ],
    }
