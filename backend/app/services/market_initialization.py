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

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import FmSave, Transfer, TransferLearningSession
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

#: 每个存档独立的初始窗口学习状态；复用学习会话的 cursor_json，无需新增迁移。
INITIALIZATION_KEY = "window_initialization"
INIT_NOT_STARTED = "NOT_STARTED"
INIT_INITIALIZING = "INITIALIZING"
INIT_PARTIAL = "PARTIAL"
INIT_COMPLETED = "COMPLETED"
INIT_BLOCKED = "BLOCKED"
INIT_BLOCKED_BY_SOURCE = "BLOCKED_BY_SOURCE"


def _load_cursor(session_row: TransferLearningSession | None) -> dict[str, Any]:
    if session_row is None or not session_row.cursor_json:
        return {}
    try:
        value = json.loads(session_row.cursor_json)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def initialization_state(session: Session, save_id: int) -> dict[str, Any]:
    """读取该存档的初始窗口学习状态；不存在时返回 NOT_STARTED。"""
    row = session.scalar(
        select(TransferLearningSession).where(TransferLearningSession.fm_save_id == save_id)
    )
    state = _load_cursor(row).get(INITIALIZATION_KEY)
    if not isinstance(state, dict):
        return {
            "save_id": save_id,
            "status": INIT_NOT_STARTED,
            "windows": [],
            "completed_at": None,
            "updated_at": None,
            "transfer_counts": {},
            "learning_version": None,
            "quality": {},
            "reason": None,
        }
    return state


def _write_initialization_state(
    session: Session, save_id: int, payload: dict[str, Any]
) -> dict[str, Any]:
    row = _learning_session(session, save_id)
    cursor = _load_cursor(row)
    cursor[INITIALIZATION_KEY] = payload
    row.cursor_json = json.dumps(cursor, ensure_ascii=False)
    session.flush()
    return payload


def _window_counts(session: Session, save_id: int, window: Any) -> dict[str, int]:
    """按窗口日期统计真实记录；窗口未知时返回全 0，不做任何推算。"""
    if not window.start_date or not window.end_date:
        return {"discovered": 0, "completed": 0, "verified": 0, "learning_eligible": 0}
    base = (
        Transfer.fm_save_id == save_id,
        Transfer.transfer_date >= window.start_date,
        Transfer.transfer_date <= window.end_date,
    )
    discovered = session.scalar(select(func.count()).select_from(Transfer).where(*base)) or 0
    completed = (
        session.scalar(
            select(func.count())
            .select_from(Transfer)
            .where(*base, Transfer.status == "completed")
        )
        or 0
    )
    verified = (
        session.scalar(
            select(func.count())
            .select_from(Transfer)
            .where(
                *base,
                Transfer.status == "completed",
                Transfer.confidence >= 0.5,
                Transfer.source.notin_(("synthetic", "simulated", "fixture")),
            )
        )
        or 0
    )
    eligible = (
        session.scalar(
            select(func.count())
            .select_from(Transfer)
            .where(
                *base,
                Transfer.status == "completed",
                Transfer.confidence >= 0.5,
                Transfer.transfer_type.in_(
                    ("PERMANENT", "FREE_UNVERIFIED", "LOAN", "permanent", "free", "loan")
                ),
            )
        )
        or 0
    )
    return {
        "discovered": int(discovered),
        "completed": int(completed),
        "verified": int(verified),
        "learning_eligible": int(eligible),
    }


def _window_payload(session: Session, save_id: int, windows: list[Any]) -> list[dict[str, Any]]:
    return [
        {
            "id": window.id,
            "season_id": window.season_id,
            "window_type": window.window_type,
            "start_date": window.start_date.isoformat() if window.start_date else None,
            "end_date": window.end_date.isoformat() if window.end_date else None,
            "source": window.source,
            "scan_status": window.scan_status,
            "coverage_status": window.coverage_status,
            **_window_counts(session, save_id, window),
        }
        for window in windows
    ]


def record_passive_window_state(
    session: Session,
    save_id: int,
    windows: list[Any],
    *,
    game_date: date | None,
    source: str = "passive_sync",
) -> dict[str, Any]:
    """被动同步后记录窗口状态，保证不点“开始学习”也能得到每存档初始化结果。

    只有两个窗口都有明确日期且扫描状态为 COMPLETED 时才允许 COMPLETED；
    真实数据源不能证明全球完整覆盖时保持 PARTIAL / BLOCKED_BY_SOURCE。
    """
    from . import market_coverage

    evidence = market_coverage.breakdown(session, save_id)
    window_rows = _window_payload(session, save_id, windows)
    known = [w for w in windows if w.start_date and w.end_date]
    window_eligible = sum(int(row["learning_eligible"]) for row in window_rows)
    window_verified = sum(int(row["verified"]) for row in window_rows)
    complete = (
        bool(known)
        and len(known) == len(windows)
        and all(window.scan_status == market_coverage.SCAN_COMPLETED for window in windows)
        and all(int(row["learning_eligible"]) > 0 for row in window_rows)
    )
    if complete:
        status = INIT_COMPLETED
    elif window_verified or window_eligible:
        status = INIT_PARTIAL
    else:
        status = INIT_BLOCKED_BY_SOURCE
    payload = {
        "save_id": save_id,
        "status": status,
        "windows": window_rows,
        "game_date": game_date.isoformat() if game_date else None,
        "source": source,
        "completed_at": utcnow().isoformat() if status == INIT_COMPLETED else None,
        "updated_at": utcnow().isoformat(),
        "transfer_counts": evidence.payload(),
        "learning_version": _learning_version(),
        "quality": {
            "windows_with_dates": len(known),
            "windows_total": len(windows),
            "window_learning_eligible": window_eligible,
            "window_verified": window_verified,
            "verified": evidence.verified,
            "auto_captured": evidence.auto_captured,
        },
        "reason": None if complete else "真实来源只能证明部分覆盖，不能标记全球完整",
    }
    return _write_initialization_state(session, save_id, payload)


def _learning_version() -> str | None:
    try:
        from . import transfer_learning

        return transfer_learning.ENGINE_VERSION
    except Exception:  # noqa: BLE001 - 版本仅用于追溯
        return None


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
            "fmsave_ledger",
            "FM27 只读存档转会账本（transfer_man）",
            SOURCE_AVAILABLE,
            True,
            "只读快照解析全球转会账本；真实存档已验证可读出交易类型、双方、日期、费用原始值与条款块。",
        ),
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
    initialization = initialization_state(session, save_id)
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
        "initialization": initialization,
        "sources": [cap.payload() for cap in source_capabilities()],
        "global_complete": False,
        "note": "全球范围数据取决于已导入的真实交易；CSV 导入不计入自动采集覆盖率。",
    }


def _try_real_source_sync(session: Session, save: FmSave) -> dict[str, Any]:
    """尝试从当前绑定存档的只读账本采集真实交易；失败只返回原因，不伪造数据。"""
    try:
        from .save_path_guard import resolve_active_save_path

        path = resolve_active_save_path(save)
    except Exception as exc:  # noqa: BLE001 - 路径不可用属于环境阻塞
        return {
            "status": "UNAVAILABLE",
            "reason": f"{type(exc).__name__}: {exc}",
            "game_date": None,
        }
    try:
        from ..models import PassiveSyncState
        from .passive_transfer.engine import BackgroundSyncConfig, save_scope_key_for
        from .save_snapshot import SaveSnapshotService
        from .transfer_ledger.sync import PassiveTransferSyncSupervisor

        # 永不直接读取游戏正在写的原文件：先生成通过一致性校验的只读快照。
        config = BackgroundSyncConfig.from_env()
        snapshot = SaveSnapshotService(config.snapshot_dir).create_snapshot(
            path, reason="v6.0.1-market-initialization"
        )
        if not snapshot.verified:
            return {
                "status": "BLOCKED",
                "reason": "存档快照未通过一致性校验，拒绝读取",
                "game_date": None,
            }
        state = session.scalar(
            select(PassiveSyncState)
            .where(PassiveSyncState.fm_save_id == save.id)
            .order_by(PassiveSyncState.updated_at.desc())
        )
        scope = state.save_scope_key if state is not None else save_scope_key_for(path, save.name)
        outcome = PassiveTransferSyncSupervisor(session).sync(
            Path(snapshot.snapshot_path), save_scope_key=scope, save_name=save.name
        )
        return {
            "status": outcome.status,
            "reason": None,
            "game_date": outcome.game_date,
            "counts": outcome.counts,
            "gate_state": outcome.gate_state,
        }
    except Exception as exc:  # noqa: BLE001 - 采集失败不能阻断初始化报告
        return {
            "status": "FAILED",
            "reason": f"{type(exc).__name__}: {exc}",
            "game_date": None,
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

    previous = initialization_state(session, save_id)
    if previous.get("status") == INIT_COMPLETED and not resume:
        return {
            "status": INIT_COMPLETED,
            "skipped": True,
            "save_id": save_id,
            "save_name": save.name,
            "initialization": previous,
            "note": "该存档已完成最近两个历史窗口的初始学习；不重复扫描。",
            "steps": [{"step": "already_initialized", "status": "OK", "detail": previous.get("completed_at")}],
            "global_complete": False,
        }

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

    _write_initialization_state(
        session,
        save_id,
        {
            **previous,
            "save_id": save_id,
            "status": INIT_INITIALIZING,
            "updated_at": utcnow().isoformat(),
            "reason": None,
        },
    )

    # 1b. 先从只读存档账本采集真实交易；有可信存档日期时用于窗口推导。
    real_sync = _try_real_source_sync(session, save)
    report(
        "collect_real_source",
        "OK" if real_sync["status"] in {"OK", "UNCHANGED"} else "BLOCKED",
        f"{real_sync['status']}" + (f"：{real_sync['reason']}" if real_sync.get("reason") else ""),
    )
    if progress_cb:
        progress_cb("collect_real_source", 1, 6)
    if cancelled():
        return {"status": "CANCELLED", "steps": steps}

    # 2. 窗口：只推导最近一个已结束的夏窗/冬窗，并区分 HISTORICAL/OPEN/UPCOMING。
    real_date: date | None = real_sync.get("game_date")
    game_date: date | None = clock.game_date if clock.is_verified else real_date
    window_trust = True if (real_date is not None and not clock.is_verified) else None
    windows = transfer_windows.ensure_windows(
        session,
        save_id,
        game_date,
        include_open=False,
        trusted_game_date=window_trust,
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

    # 6. 更新学习会话与每存档初始化状态
    initialization = record_passive_window_state(
        session, save_id, windows, game_date=game_date, source="market_initialize"
    )
    session_row = _learning_session(session, save_id)
    session_row.last_learning_at = utcnow()
    session_row.learning_cycles = int(session_row.learning_cycles or 0) + 1
    session_row.last_error = None
    session.commit()

    if progress_cb:
        progress_cb("finalize", 6, 6)

    real_global = initialization["status"] == INIT_COMPLETED
    evidence = market_coverage.breakdown(session, save_id)
    overall = (
        "COMPLETED"
        if initialization["status"] == INIT_COMPLETED
        else "PARTIAL"
        if sample or evidence.captured
        else "BLOCKED_BY_SOURCE"
    )
    return {
        "status": overall,
        "save_id": save_id,
        "save_name": save.name,
        "game_date": clock.payload(),
        "real_source": real_sync,
        "initialization": initialization,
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
            "只读存档 transfer_man 是滚动窗口，不保存多年完整历史；全球覆盖不能标记 COMPLETED。",
            "Deal Table / 界面 OCR 仍受限，不能作为全球历史交易的主来源。",
            "CSV/JSON 导入只算 IMPORTED，不计入自动采集覆盖率。",
            "条款触发与支付结果不在存档中，相关字段保持 NOT_AVAILABLE。",
        ],
    }
