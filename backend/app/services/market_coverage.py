"""V4.4.6 P0-1 / P0-2：覆盖统计口径与扫描状态机。

历史转会记录必须按「证据强度」分开统计，禁止把导入条数直接当成全球自动采集覆盖：

* ``DISCOVERED``：记录存在（已入库）；
* ``CAPTURED``：结构化字段可用（有日期、球员与至少一方俱乐部）；
* ``VERIFIED``：结构与来源都达到验证门槛（已完成、置信度足够、非合成数据）；
* ``FAILED``：字段缺失或状态为 unknown/cancelled，无法参与统计；
* ``UNSUPPORTED``：合成/演示或来源声明不支持历史交易，不能算真实覆盖；
* ``REVIEW_REQUIRED``：结构可用但置信度不足或缺币种，需要人工复核。

扫描状态（``SCAN_STATES``）是独立状态机：只要窗口内存在交易，**不能**直接推导为
``COMPLETED``；``COMPLETED`` 只能由「有明确分母并且全部验证通过」的真实来源显式给出。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Transfer, TransferSource

SCAN_NOT_STARTED = "NOT_STARTED"
SCAN_QUEUED = "QUEUED"
SCAN_SCANNING = "SCANNING"
SCAN_PARTIAL = "PARTIAL"
SCAN_COMPLETED = "COMPLETED"
SCAN_BLOCKED = "BLOCKED"
SCAN_FAILED = "FAILED"
SCAN_CANCELLED = "CANCELLED"

SCAN_STATES = (
    SCAN_NOT_STARTED,
    SCAN_QUEUED,
    SCAN_SCANNING,
    SCAN_PARTIAL,
    SCAN_COMPLETED,
    SCAN_BLOCKED,
    SCAN_FAILED,
    SCAN_CANCELLED,
)

SCAN_TRANSITIONS: dict[str, frozenset[str]] = {
    SCAN_NOT_STARTED: frozenset({SCAN_QUEUED, SCAN_BLOCKED, SCAN_CANCELLED}),
    SCAN_QUEUED: frozenset({SCAN_SCANNING, SCAN_BLOCKED, SCAN_FAILED, SCAN_CANCELLED}),
    SCAN_SCANNING: frozenset(
        {SCAN_PARTIAL, SCAN_COMPLETED, SCAN_BLOCKED, SCAN_FAILED, SCAN_CANCELLED}
    ),
    SCAN_PARTIAL: frozenset(
        {SCAN_QUEUED, SCAN_SCANNING, SCAN_COMPLETED, SCAN_BLOCKED, SCAN_FAILED, SCAN_CANCELLED}
    ),
    SCAN_BLOCKED: frozenset({SCAN_QUEUED, SCAN_PARTIAL, SCAN_CANCELLED}),
    SCAN_FAILED: frozenset({SCAN_QUEUED, SCAN_CANCELLED}),
    SCAN_COMPLETED: frozenset({SCAN_QUEUED}),
    SCAN_CANCELLED: frozenset({SCAN_QUEUED}),
}

DISCOVERED = "DISCOVERED"
CAPTURED = "CAPTURED"
VERIFIED = "VERIFIED"
FAILED = "FAILED"
UNSUPPORTED = "UNSUPPORTED"
REVIEW_REQUIRED = "REVIEW_REQUIRED"

EVIDENCE_STATES = (DISCOVERED, CAPTURED, VERIFIED, FAILED, UNSUPPORTED, REVIEW_REQUIRED)

_FAILED_STATUSES = frozenset({"unknown", "cancelled"})
# 只有这些来源类型算「自动采集」；CSV/JSON/手工导入永远不增加自动覆盖率。
AUTO_SOURCE_KINDS = frozenset({"reader", "live_reader", "deal_table", "ocr", "save_parse", "auto"})
#: 历史账本直接使用 ``transfers.source`` 名称；没有 ``transfer_sources`` 行时也必须
#: 识别为自动只读来源，否则真实自动采集会被误计为“导入”。
AUTO_SOURCE_NAMES = frozenset(
    {"fm27_transfer_man", "passive_sync", "fmsave", "transfer_ledger", "transfer_man"}
)
IMPORT_SOURCE_KINDS = frozenset({"csv", "json", "manual"})
IMPORT_SOURCE_NAMES = frozenset(
    {"import", "imported", "csv", "json", "manual", "upload", "seed", "user_import"}
)
_SYNTHETIC_KINDS = frozenset({"synthetic", "synthetic_fixture", "simulated"})
_SYNTHETIC_PREFIXES = ("synthetic", "simulated", "fixture")
# 验证门槛：低于该置信度的记录必须人工复核，不能自动标记 VERIFIED。
VERIFICATION_CONFIDENCE = 0.5


class InvalidScanTransition(ValueError):
    """不允许的扫描状态跳转。"""


def validate_scan_transition(current: str, target: str) -> str:
    """校验并返回目标状态；非法跳转直接抛错，避免状态被静默改写。"""
    if current not in SCAN_STATES or target not in SCAN_STATES:
        raise InvalidScanTransition(f"未知扫描状态：{current!r} → {target!r}")
    if target == current:
        return target
    if target not in SCAN_TRANSITIONS[current]:
        raise InvalidScanTransition(f"不允许的扫描状态跳转：{current} → {target}")
    return target


def transition_scan_state(window: Any, target: str) -> str:
    """在 ``TransferWindow`` 上执行一次合法状态跳转。"""
    current = window.scan_status or SCAN_NOT_STARTED
    window.scan_status = validate_scan_transition(current, target)
    return window.scan_status


def invalid_scan_state_reason(state: str) -> str | None:
    """用户可读的状态说明；COMPLETED 必须附有真实分母。"""
    return {
        SCAN_NOT_STARTED: "尚未开始扫描",
        SCAN_QUEUED: "已排队，等待后台任务",
        SCAN_SCANNING: "正在扫描",
        SCAN_PARTIAL: "只覆盖了部分范围，不能视为全球完整采集",
        SCAN_COMPLETED: "已按明确分母完成扫描并全部验证",
        SCAN_BLOCKED: "没有可用的真实自动来源",
        SCAN_FAILED: "扫描失败，可安全重试",
        SCAN_CANCELLED: "扫描已取消",
    }.get(state)


@dataclass(frozen=True)
class CoverageBreakdown:
    """一个范围（窗口/俱乐部/全存档）的证据统计。"""

    discovered: int = 0
    captured: int = 0
    verified: int = 0
    failed: int = 0
    unsupported: int = 0
    review_required: int = 0
    imported: int = 0
    auto_captured: int = 0
    auto_verified: int = 0
    unclassified: int = 0

    def payload(self) -> dict[str, int | bool]:
        return {
            "discovered": self.discovered,
            "captured": self.captured,
            "verified": self.verified,
            "failed": self.failed,
            "unsupported": self.unsupported,
            "review_required": self.review_required,
            "imported": self.imported,
            "auto_captured": self.auto_captured,
            "auto_verified": self.auto_verified,
            "unclassified": self.unclassified,
            "auto_coverage_available": self.auto_captured > 0,
        }


def source_kinds(session: Session) -> dict[int, str]:
    rows = session.execute(select(TransferSource.id, TransferSource.kind)).all()
    return {int(source_id): str(kind or "").lower() for source_id, kind in rows}


def is_synthetic_source(kind: str, source_name: str | None) -> bool:
    name = (source_name or "").lower()
    return kind in _SYNTHETIC_KINDS or any(name.startswith(prefix) for prefix in _SYNTHETIC_PREFIXES)


def is_auto_source(kind: str) -> bool:
    return kind in AUTO_SOURCE_KINDS or kind in AUTO_SOURCE_NAMES


def classify_transfer(transfer: Transfer, kind: str = "") -> str:
    """单条记录的证据状态；按最强证据优先，未知来源不做乐观推断。"""
    if is_synthetic_source(kind, transfer.source):
        return UNSUPPORTED
    if transfer.status in _FAILED_STATUSES or transfer.transfer_date is None:
        return FAILED
    structured = bool(transfer.player_name) and (
        transfer.from_club_id is not None
        or transfer.to_club_id is not None
        or transfer.from_club_name
        or transfer.to_club_name
    )
    if not structured:
        return FAILED
    confidence = transfer.confidence
    if confidence is not None and confidence < VERIFICATION_CONFIDENCE:
        return REVIEW_REQUIRED
    if not (transfer.currency or "").strip():
        return REVIEW_REQUIRED
    if transfer.status == "completed":
        return VERIFIED
    return CAPTURED


def breakdown(
    session: Session,
    save_id: int,
    condition: Any | None = None,
) -> CoverageBreakdown:
    """按证据状态统计真实记录；导入与自动采集分开计数。"""
    stmt = select(Transfer).where(Transfer.fm_save_id == save_id)
    if condition is not None:
        stmt = stmt.where(condition)
    rows: Iterable[Transfer] = session.scalars(stmt).all()
    return breakdown_from_rows(session, rows)


def breakdown_from_rows(
    session: Session, rows: Iterable[Transfer]
) -> CoverageBreakdown:
    """对已筛选的记录集合做证据统计（窗口/月份粗筛后复用）。"""
    kinds = source_kinds(session)
    counts = {state: 0 for state in EVIDENCE_STATES}
    imported = 0
    auto_captured = 0
    auto_verified = 0
    unclassified = 0
    discovered = 0
    for row in rows:
        discovered += 1
        # 账本记录没有 ``transfer_sources`` 行时，用 ``transfers.source`` 名称判定；
        # 不能让真实自动来源因为缺一条来源字典就降级成“导入”。
        kind = kinds.get(int(row.source_id), "") if row.source_id else ""
        if not kind:
            kind = (row.source or "").strip().lower()
        state = classify_transfer(row, kind)
        counts[state] += 1
        if is_auto_source(kind):
            if state in {CAPTURED, VERIFIED, REVIEW_REQUIRED}:
                auto_captured += 1
            if state == VERIFIED:
                auto_verified += 1
        elif kind in IMPORT_SOURCE_KINDS or kind in IMPORT_SOURCE_NAMES:
            imported += 1
        elif row.source_id is None and not kind:
            # 旧记录缺少来源字典且没有来源名：保持历史“导入”口径，避免把既有数据
            # 突然变成未分类；有名称但未知的来源才计入 unclassified。
            imported += 1
        else:
            # 未登记来源既不能算导入，也不能算自动覆盖。
            unclassified += 1
    return CoverageBreakdown(
        discovered=discovered,
        captured=counts[CAPTURED] + counts[VERIFIED] + counts[REVIEW_REQUIRED],
        verified=counts[VERIFIED],
        failed=counts[FAILED],
        unsupported=counts[UNSUPPORTED],
        review_required=counts[REVIEW_REQUIRED],
        imported=imported,
        auto_captured=auto_captured,
        auto_verified=auto_verified,
        unclassified=unclassified,
    )


def derive_scan_state(
    stats: CoverageBreakdown,
    *,
    cancelled: bool = False,
    failed: bool = False,
    auto_source_available: bool = False,
    auto_source_complete: bool = False,
) -> tuple[str, str]:
    """由证据推导扫描状态。

    ``COMPLETED`` 额外要求：自动来源可用且本次扫描声明完整覆盖；仅有导入记录时永远是
    ``PARTIAL``。任何一步都没有时返回 ``BLOCKED``，不把「没有数据」写成完成。
    """
    if cancelled:
        return SCAN_CANCELLED, "任务被取消，已完成部分保留"
    if failed:
        return SCAN_FAILED, "扫描失败，可安全重试"
    if stats.captured == 0 and stats.failed == 0 and stats.unsupported == 0:
        return SCAN_BLOCKED, "没有可用的真实历史交易来源"
    if stats.captured == 0:
        return SCAN_BLOCKED, "仅有失败或不支持的记录，不能视为已采集"
    if auto_source_available and auto_source_complete and stats.verified > 0:
        return SCAN_COMPLETED, "自动来源声明的完整范围已全部验证"
    if stats.auto_captured == 0:
        return SCAN_PARTIAL, "只有导入数据，自动采集覆盖率为 0"
    return SCAN_PARTIAL, "自动采集只覆盖部分范围，缺少可验证的全球分母"
