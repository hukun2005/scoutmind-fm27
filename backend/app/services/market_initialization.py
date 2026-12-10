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

from ..models import (
    FmSave,
    PlayerInstance,
    PlayerSnapshot,
    Transfer,
    TransferClause,
    TransferLearningSession,
    TransferPaymentInstallment,
)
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
INIT_WINDOW_RULE_UNKNOWN = transfer_windows.WINDOW_RULE_UNKNOWN
INIT_DATE_UNVERIFIED = transfer_windows.DATE_UNVERIFIED
INIT_FAILED = "FAILED"
INIT_SCANNING = "SCANNING"

WINDOW_NAME = {transfer_windows.WINDOW_SUMMER: "夏窗", transfer_windows.WINDOW_WINTER: "冬窗"}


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
    zero = {
        "discovered": 0,
        "completed": 0,
        "verified": 0,
        "partially_verified": 0,
        "registration_moves": 0,
        "with_fee": 0,
        "learning_eligible": 0,
    }
    if not window.start_date or not window.end_date:
        return zero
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
                Transfer.verification_status == "VERIFIED",
                Transfer.source.notin_(("synthetic", "simulated", "fixture")),
            )
        )
        or 0
    )
    partially_verified = (
        session.scalar(
            select(func.count())
            .select_from(Transfer)
            .where(
                *base,
                Transfer.status == "completed",
                Transfer.verification_status == "PARTIALLY_VERIFIED",
                Transfer.source.notin_(("synthetic", "simulated", "fixture")),
            )
        )
        or 0
    )
    registration_moves = (
        session.scalar(
            select(func.count())
            .select_from(Transfer)
            .where(*base, Transfer.status == "completed", Transfer.source == "fm27_club_join")
        )
        or 0
    )
    with_fee = (
        session.scalar(
            select(func.count())
            .select_from(Transfer)
            .where(
                *base,
                Transfer.status == "completed",
                (Transfer.base_fee.is_not(None)) | (Transfer.fee_paid.is_not(None)),
            )
        )
        or 0
    )
    # 以入库时维护的 learning_eligible 为准，避免窗口统计与 AI 学习准入各有一套类型白名单。
    eligible = (
        session.scalar(
            select(func.count())
            .select_from(Transfer)
            .where(
                *base,
                Transfer.status == "completed",
                Transfer.learning_eligible.is_(True),
                Transfer.source.notin_(("synthetic", "simulated", "fixture")),
            )
        )
        or 0
    )
    return {
        "discovered": int(discovered),
        "completed": int(completed),
        "verified": int(verified),
        "partially_verified": int(partially_verified),
        "registration_moves": int(registration_moves),
        "with_fee": int(with_fee),
        "learning_eligible": int(eligible),
    }


def _window_terms(session: Session, save_id: int, window: Any) -> dict[str, int]:
    """窗口内结构化条款与分期数量；未知窗口返回 0。"""
    zero = {
        "clause_records": 0,
        "transfers_with_clauses": 0,
        "clause_verified": 0,
        "installments": 0,
    }
    if not window.start_date or not window.end_date:
        return zero
    base = (
        Transfer.fm_save_id == save_id,
        Transfer.transfer_date >= window.start_date,
        Transfer.transfer_date <= window.end_date,
    )
    clause_join = select(func.count(TransferClause.id)).join(
        Transfer, Transfer.id == TransferClause.transfer_id
    ).where(*base)
    clause_records = session.scalar(clause_join) or 0
    transfers_with_clauses = (
        session.scalar(
            select(func.count(func.distinct(TransferClause.transfer_id))).join(
                Transfer, Transfer.id == TransferClause.transfer_id
            ).where(*base)
        )
        or 0
    )
    clause_verified = (
        session.scalar(
            select(func.count(TransferClause.id))
            .join(Transfer, Transfer.id == TransferClause.transfer_id)
            .where(*base, TransferClause.verification_status == "VERIFIED")
        )
        or 0
    )
    installments = (
        session.scalar(
            select(func.count(TransferPaymentInstallment.id))
            .join(Transfer, Transfer.id == TransferPaymentInstallment.transfer_id)
            .where(*base)
        )
        or 0
    )
    return {
        "clause_records": int(clause_records),
        "transfers_with_clauses": int(transfers_with_clauses),
        "clause_verified": int(clause_verified),
        "installments": int(installments),
    }


def _window_status(window: Any, counts: dict[str, int], game_date: date | None) -> str:
    """单个窗口的显式状态，不使用模糊的“学习中”。"""
    if not window.start_date or not window.end_date:
        return INIT_DATE_UNVERIFIED if game_date is None else INIT_WINDOW_RULE_UNKNOWN
    scan = window.scan_status or "NOT_STARTED"
    if scan == "FAILED":
        return INIT_FAILED
    if scan in {"QUEUED", "SCANNING"}:
        return INIT_SCANNING
    if scan == "COMPLETED" and counts["verified"] > 0:
        return INIT_COMPLETED
    if counts["learning_eligible"] or counts["verified"]:
        return INIT_PARTIAL
    # 加盟日期来源是真实注册事实，但没有费用/卖方/类型，只能 PARTIAL，不能 COMPLETED。
    if counts.get("partially_verified") or counts.get("registration_moves"):
        return INIT_PARTIAL
    if scan == "NOT_STARTED":
        # 已经结束的历史窗口在同步后仍无任何真实记录：这是数据源阻断，不是“尚未开始”。
        if window.end_date and game_date and window.end_date < game_date:
            return INIT_BLOCKED_BY_SOURCE
        return INIT_NOT_STARTED
    return INIT_BLOCKED_BY_SOURCE


def _window_sources(session: Session, save_id: int, window: Any) -> list[str]:
    if not window.start_date or not window.end_date:
        return []
    rows = session.execute(
        select(Transfer.source)
        .where(
            Transfer.fm_save_id == save_id,
            Transfer.transfer_date >= window.start_date,
            Transfer.transfer_date <= window.end_date,
        )
        .distinct()
    ).scalars()
    return sorted({str(item) for item in rows if item})


def _window_payload(
    session: Session, save_id: int, windows: list[Any], *, game_date: date | None = None
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for window in windows:
        counts = _window_counts(session, save_id, window)
        terms = _window_terms(session, save_id, window)
        status = _window_status(window, counts, game_date)
        excluded = max(0, counts["discovered"] - counts["learning_eligible"])
        complete_terms = min(terms["transfers_with_clauses"], counts["learning_eligible"])
        partial_terms = max(0, counts["learning_eligible"] - complete_terms)
        is_current = bool(
            game_date and window.start_date and window.end_date
            and window.start_date <= game_date <= window.end_date
        )
        if counts["with_fee"]:
            data_quality = "FEE_VERIFIED"
        elif counts["registration_moves"]:
            data_quality = "REGISTRATION_ONLY"
        elif counts["discovered"]:
            data_quality = "PENDING_ONLY"
        else:
            data_quality = "NONE"
        rows.append(
            {
                "id": window.id,
                "batch_id": f"{save_id}:{window.season_id}:{window.window_type}",
                "window_name": WINDOW_NAME.get(window.window_type, "未知窗口"),
                "season_id": window.season_id,
                "window_type": window.window_type,
                "start_date": window.start_date.isoformat() if window.start_date else None,
                "end_date": window.end_date.isoformat() if window.end_date else None,
                "source": window.source,
                "sources": _window_sources(session, save_id, window),
                "phase": "CURRENT" if is_current else "HISTORICAL",
                "data_quality": data_quality,
                "scan_status": window.scan_status,
                "coverage_status": window.coverage_status,
                "status": status,
                **counts,
                **terms,
                "complete_terms": int(complete_terms),
                "partial_terms": int(partial_terms),
                "excluded": {
                    "total": int(excluded),
                    "reasons": {
                        "not_completed": int(max(0, counts["discovered"] - counts["completed"])),
                        "registration_without_terms": int(
                            min(counts["completed"], counts["registration_moves"])
                        ),
                        "not_verified": int(
                            max(
                                0,
                                counts["completed"]
                                - counts["verified"]
                                - counts["registration_moves"],
                            )
                        ),
                        "type_not_learning_eligible": int(
                            max(0, counts["verified"] - counts["learning_eligible"])
                        ),
                    },
                },
                "learning_version": _learning_version(),
                "selection_rule_version": transfer_windows.SELECTION_RULE_VERSION,
                "last_scanned_at": (
                    window.last_scanned_at.isoformat() if window.last_scanned_at else None
                ),
                "updated_at": utcnow().isoformat(),
                "progress": {
                    "stage": window.scan_status or "NOT_STARTED",
                    "terminal": status
                    in {INIT_COMPLETED, INIT_PARTIAL, INIT_BLOCKED_BY_SOURCE, INIT_FAILED},
                },
            }
        )
    return rows


def _selection_from_windows(
    save_id: int,
    windows: list[Any],
    window_rows: list[dict[str, Any]],
    game_date: date | None,
) -> dict[str, Any]:
    historical_rows = [
        row
        for row in window_rows
        if row.get("end_date") and game_date and row["end_date"] < game_date.isoformat()
    ]
    by_type = {row["window_type"]: row for row in historical_rows}
    summer = by_type.get(transfer_windows.WINDOW_SUMMER, {})
    winter = by_type.get(transfer_windows.WINDOW_WINTER, {})
    if game_date is None:
        status = INIT_DATE_UNVERIFIED
        evidence = transfer_windows.SOURCE_UNKNOWN
    elif all(row.get("start_date") for row in (summer, winter)):
        status = transfer_windows.SELECTION_SELECTED
        evidence = transfer_windows.SOURCE_REFERENCE_POLICY
    else:
        status = INIT_WINDOW_RULE_UNKNOWN
        evidence = transfer_windows.SOURCE_DEFAULT_REFERENCE

    def entry(row: dict[str, Any]) -> dict[str, Any] | None:
        if not row.get("start_date"):
            return None
        return {
            "window_type": row["window_type"],
            "season_id": row["season_id"],
            "start_date": row["start_date"],
            "end_date": row["end_date"],
            "completion_status": transfer_windows.SELECTION_COMPLETED,
            "source": row.get("source"),
        }

    return {
        "save_id": save_id,
        "verified_game_date": game_date.isoformat() if game_date else None,
        "selection_timestamp": utcnow().isoformat(),
        "selection_rule_version": transfer_windows.SELECTION_RULE_VERSION,
        "evidence_source": evidence,
        "status": status,
        "latest_completed_summer_window": entry(summer),
        "latest_completed_winter_window": entry(winter),
    }


def record_passive_window_state(
    session: Session,
    save_id: int,
    windows: list[Any],
    *,
    game_date: date | None,
    source: str = "passive_sync",
    selection: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """被动同步后记录窗口状态，保证不点“开始学习”也能得到每存档初始化结果。

    两个窗口各自生成独立学习批次；只有两个窗口都有明确日期、扫描完成且都有准入样本时
    才允许 COMPLETED。数据源无法证明完整覆盖时保持 PARTIAL / BLOCKED_BY_SOURCE；
    日期不可信或无窗口规则时分别返回 DATE_UNVERIFIED / WINDOW_RULE_UNKNOWN。
    """
    from . import market_coverage

    evidence = market_coverage.breakdown(session, save_id)
    window_rows = _window_payload(session, save_id, windows, game_date=game_date)
    known = [w for w in windows if w.start_date and w.end_date]
    window_eligible = sum(int(row["learning_eligible"]) for row in window_rows)
    window_verified = sum(int(row["verified"]) for row in window_rows)
    complete = (
        bool(known)
        and len(known) == len(windows)
        and all(window.scan_status == market_coverage.SCAN_COMPLETED for window in windows)
        and all(int(row["learning_eligible"]) > 0 for row in window_rows)
    )
    if game_date is None and not known:
        status = INIT_DATE_UNVERIFIED
        reason = "当前存档没有可信游戏日期，未生成历史窗口"
    elif not known:
        status = INIT_WINDOW_RULE_UNKNOWN
        reason = "该国家/联赛没有可验证的窗口日期规则"
    elif complete:
        status = INIT_COMPLETED
        reason = None
    elif window_verified or window_eligible or any(
        int(row.get("partially_verified") or 0) for row in window_rows
    ):
        status = INIT_PARTIAL
        reason = "真实来源只能证明部分覆盖，不能标记全球完整"
    else:
        status = INIT_BLOCKED_BY_SOURCE
        reason = "两个窗口均没有合格的真实成交样本"
    selection_payload = selection or _selection_from_windows(
        save_id, windows, window_rows, game_date
    )
    try:
        from . import transfer_learning

        transfer_learning.backfill_event_window_evidence(session, save_id)
    except Exception:  # noqa: BLE001 - 追溯补写不能阻断窗口状态
        pass
    payload = {
        "save_id": save_id,
        "status": status,
        "windows": window_rows,
        "batches": window_rows,
        "selection": selection_payload,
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
        "reason": reason,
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
            "club_join_dates",
            "FM27 存档球员加盟日期（注册变更）",
            SOURCE_PARTIAL,
            True,
            "真实存档字段 club_join_date：可恢复球员、买方俱乐部与日期；无卖方、费用、类型与条款，"
            "只按 PARTIALLY_VERIFIED 注册变更入库，不进入金额学习。",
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


def save_start_date(session: Session, save_id: int) -> date | None:
    """存档起始边界：优先使用已持久化的字段，否则取存档内最早可信快照日期并写回。"""
    save = session.get(FmSave, save_id)
    if save is not None and save.start_game_date is not None:
        return save.start_game_date
    value = session.scalar(
        select(func.min(PlayerSnapshot.game_date))
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(PlayerInstance.fm_save_id == save_id, PlayerSnapshot.game_date.is_not(None))
    )
    if value is not None and save is not None:
        save.start_game_date = value
        save.start_season = transfer_windows.season_for_date(value)
        session.flush()
    return value


def _latest_transfer_season(session: Session, save_id: int) -> str | None:
    """存档里最近的赛季标签；没有可用日期时的兜底。"""
    return session.scalar(
        select(Transfer.season)
        .where(Transfer.fm_save_id == save_id, Transfer.season.is_not(None))
        .order_by(Transfer.season.desc())
        .limit(1)
    )


def _learning_data_source(session: Session, save_id: int, clock) -> dict[str, Any]:  # noqa: ANN001
    """AI 学习与市场基线使用的赛季来源；优先当前存档日期，其次最近有数据的赛季。"""
    game_date = clock.game_date if getattr(clock, "is_verified", False) else None
    if game_date is not None:
        season = transfer_windows.season_for_date(game_date)
        scope = "current_season"
        description = "AI 学习使用当前存档赛季的真实转会（不含注册变更与历史窗口）"
    else:
        season = _latest_transfer_season(session, save_id)
        scope = "latest_season" if season else "unknown"
        description = (
            "存档未提供可信游戏日期，暂用最近有数据的赛季"
            if season
            else "没有可用赛季数据：学习结果只基于本存档已导入的交易"
        )
    return {
        "season": season,
        "label": f"{season} 赛季" if season else "赛季未知",
        "scope": scope,
        "game_date": game_date.isoformat() if game_date else None,
        "start_date": (start.isoformat() if (start := save_start_date(session, save_id)) else None),
        "description": description,
    }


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
    data_source = _learning_data_source(session, save_id, clock)
    isolated_registration_changes = int(
        session.scalar(
            select(func.count())
            .select_from(Transfer)
            .where(Transfer.fm_save_id == save_id, Transfer.source == "fm27_club_join")
        )
        or 0
    )
    return {
        "save_id": save_id,
        "game_date": clock.to_meta(),
        "windows": coverage["windows"],
        "coverage": coverage,
        "data_source": data_source,
        # 历史样本隔离审计：注册变更不进入学习与统计，但保留原始证据与原因。
        "isolated_samples": {
            "reason": "registration_changes_before_save_boundary",
            "source": "fm27_club_join",
            "count": isolated_registration_changes,
            "policy": "不参与 AI 学习、不计入当前存档转会统计，原始记录保留",
        },
        "transfers": {
            **evidence.payload(),
            "clauses": clause_counts["total"],
            "clause_by_type": clause_counts["by_type"],
            "clauses_note": "条款记录为原始交易数据统计，V6.6 起不参与 AI 学习。",
        },
        # V6.6：历史条款 AI 学习已停用；这里只暴露状态，不提供进度/置信度/偏好。
        "clause_learning": "DISABLED",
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
        country, league = transfer_windows.resolve_club_scope(session, save.id)
        outcome = PassiveTransferSyncSupervisor(session).sync(
            Path(snapshot.snapshot_path),
            save_scope_key=scope,
            save_name=save.name,
            country=country or league,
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
    country: str | None = None,
    league: str | None = None,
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
    scope_country, scope_league = transfer_windows.resolve_club_scope(session, save_id)
    if country is not None or league is not None:
        scope_country, scope_league = country or scope_country, league or scope_league
    selection = transfer_windows.select_historical_windows(
        save_id,
        game_date,
        country=scope_country,
        league=scope_league,
    )
    # 当前开放窗口不进入历史初始批次，但必须作为 CURRENT 增量批次展示，
    # 否则用户看不到刚完成的真实交易与 AI 实际学习样本。
    windows = transfer_windows.ensure_learning_windows(
        session,
        save_id,
        game_date,
        country=scope_country,
        league=scope_league,
        trusted_game_date=window_trust,
    )
    save_start = save_start_date(session, save_id)
    if save_start is not None:
        # 存档起始边界之前结束的历史窗口不回填、不扫描、不生成学习批次。
        windows = [
            window
            for window in windows
            if window.end_date is None or window.end_date >= save_start
        ]
    window_states = [
        {
            "season_id": window.season_id,
            "window_type": window.window_type,
            "start_date": window.start_date.isoformat() if window.start_date else None,
            "end_date": window.end_date.isoformat() if window.end_date else None,
            "window_status": selection.get(
                "summer" if window.window_type == transfer_windows.WINDOW_SUMMER else "winter", {}
            ).get("status"),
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
    knowledge_criteria: dict[str, Any] = {"season": season, "strict_season": True}
    if save_start is not None:
        knowledge_criteria["min_date"] = save_start.isoformat()
    knowledge: dict[str, Any] = {"all": market_knowledge.market_baseline(session, save_id, knowledge_criteria)}
    for group in _POSITION_GROUPS:
        knowledge[group] = market_knowledge.market_baseline(
            session, save_id, {**knowledge_criteria, "position_group": group}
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
        session,
        save_id,
        windows,
        game_date=game_date,
        source="market_initialize",
        selection=selection,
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
        "selection": selection,
        "batches": initialization.get("batches", []),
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
