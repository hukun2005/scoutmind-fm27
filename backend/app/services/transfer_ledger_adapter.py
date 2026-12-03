"""转会账本适配层：兼容 PR #57 合并前后的两种数据结构。

PR #57（``feat/v453r1-transfer-ledger``）尚未合并，本分支不允许依赖其代码，
也不允许复制一份转会账本。因此所有新功能只通过本适配层读取：

* 合并前：以既有 ``transfer_history`` + ``transfer_raw`` 为事实来源；
* 合并后：``Transfer`` 新增 ``player_uid / from_club_uid / to_club_uid /
  verification_status / terms_status / learning_eligible`` 等列时，自动读取这些列；
* 条款结果/分期表（``transfer_clause_outcomes`` / ``transfer_payment_installments``）
  只在真正存在时标记 AVAILABLE，否则明确 ``NOT_AVAILABLE``，不伪造数据。

适配层只做读取与能力探测，不写任何表。
"""

from __future__ import annotations

import importlib.util
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from ..models import Transfer
from ..utils import iso


def _module_available(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _table_columns(db: Session, table: str) -> set[str]:
    try:
        return {column["name"] for column in inspect(db.get_bind()).get_columns(table)}
    except Exception:  # pragma: no cover - 表不存在/方言差异
        return set()


def capabilities(db: Session | None = None) -> dict[str, Any]:
    """报告当前代码/数据库具备哪些转会数据能力（用于兼容性验收）。"""
    columns: set[str] = set()
    tables: set[str] = set()
    if db is not None:
        columns = _table_columns(db, "transfer_history")
        try:
            tables = set(inspect(db.get_bind()).get_table_names())
        except Exception:  # pragma: no cover
            tables = set()
    ledger_module = _module_available("app.services.transfer_ledger")
    forensics_module = _module_available("app.services.fm27_transfer_forensics")
    return {
        "ledger_module": ledger_module,
        "forensics_module": forensics_module,
        "transfer_uid_columns": sorted(
            columns & {"player_uid", "from_club_uid", "to_club_uid", "record_kind", "section_schema"}
        ),
        "verification_columns": sorted(columns & {"verification_status", "terms_status", "learning_eligible"}),
        "clause_outcomes": "transfer_clause_outcomes" in tables,
        "payment_installments": "transfer_payment_installments" in tables,
        "ledger_runs": "transfer_ledger_runs" in tables,
        "source": "transfer_ledger_adapter",
        "note": (
            "适配层按运行时列/表存在与否切换；PR #57 合并后无需改动调用方，"
            "未合并时使用既有 transfer_history 作为事实来源，不复制账本。"
        ),
    }


@dataclass(frozen=True)
class LedgerTransfer:
    """跨版本统一的交易视图（只包含存得下的事实）。"""

    transfer_id: int
    source_record_id: str
    player_name: str
    player_uid: str | None
    buyer_club_id: int | None
    seller_club_id: int | None
    buyer_club_name: str | None
    seller_club_name: str | None
    buyer_uid: str | None
    seller_uid: str | None
    transfer_type: str
    status: str
    status_raw: str | None
    transfer_date: date
    game_date: date | None
    currency: str | None
    base_fee: float | None
    fee_paid: float | None
    loan_fee: float | None
    addons_potential: float | None
    sell_on_pct: float | None
    verification_status: str
    learning_eligible: bool
    terms_status: str | None
    source: str
    confidence: float | None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["transfer_date"] = iso(self.transfer_date)
        payload["game_date"] = iso(self.game_date)
        return payload


def _derive_verification(transfer: Transfer, has_column: bool) -> str:
    if has_column:
        value = getattr(transfer, "verification_status", None)
        if value:
            return str(value)
    if (transfer.source or "").lower() in {"synthetic_fixture", "demo"}:
        return "UNVERIFIED"
    if transfer.status == "completed" and transfer.base_fee is not None:
        return "PARTIALLY_VERIFIED"
    if transfer.status == "completed":
        return "PARTIALLY_VERIFIED"
    return "UNVERIFIED"


def list_transfers(
    db: Session,
    save_id: int,
    *,
    include_pending: bool = True,
    limit: int = 5000,
    offset: int = 0,
) -> list[LedgerTransfer]:
    """读取统一视图；不合并不同交易，也不把未完成交易当成成交。

    ``offset`` 支持分页续读（超大存档不需要一次性加载全部交易）。
    """
    columns = _table_columns(db, "transfer_history")
    has_verification = "verification_status" in columns
    stmt = select(Transfer).where(Transfer.fm_save_id == save_id)
    if not include_pending:
        stmt = stmt.where(Transfer.status == "completed")
    rows = db.scalars(
        stmt.order_by(Transfer.transfer_date.desc(), Transfer.id.desc())
        .limit(limit)
        .offset(max(0, int(offset)))
    )
    result: list[LedgerTransfer] = []
    for row in rows:
        verification = _derive_verification(row, has_verification)
        eligible = bool(getattr(row, "learning_eligible", False)) if "learning_eligible" in columns else (
            row.status == "completed" and row.currency is not None
        )
        result.append(
            LedgerTransfer(
                transfer_id=int(row.id),
                source_record_id=row.source_record_id,
                player_name=row.player_name,
                player_uid=getattr(row, "player_uid", None),
                buyer_club_id=row.to_club_id,
                seller_club_id=row.from_club_id,
                buyer_club_name=row.to_club_name,
                seller_club_name=row.from_club_name,
                buyer_uid=getattr(row, "to_club_uid", None),
                seller_uid=getattr(row, "from_club_uid", None),
                transfer_type=(row.transfer_type or "").strip().lower(),
                status=row.status,
                status_raw=(
                    None
                    if getattr(row, "raw_status_code", None) is None
                    else str(getattr(row, "raw_status_code"))
                ),
                transfer_date=row.transfer_date,
                game_date=getattr(row, "game_date", None),
                currency=row.currency,
                base_fee=row.base_fee,
                fee_paid=row.fee_paid,
                loan_fee=row.loan_fee,
                addons_potential=row.addons_potential,
                sell_on_pct=row.sell_on_clause_pct,
                verification_status=verification,
                learning_eligible=eligible,
                terms_status=getattr(row, "terms_status", None),
                source=row.source,
                confidence=row.confidence,
            )
        )
    return result


def status_summary(db: Session, save_id: int) -> dict[str, int]:
    """按状态分类计数：已完成 / 待生效 / 其他；未完成绝不并入成交。"""
    summary = {"completed": 0, "pending": 0, "other": 0, "total": 0}
    for row in list_transfers(db, save_id, include_pending=True, limit=100000):
        summary["total"] += 1
        if row.status == "completed":
            summary["completed"] += 1
        elif row.status in {"pending", "agreed", "future", "scheduled"}:
            summary["pending"] += 1
        else:
            summary["other"] += 1
    return summary


__all__ = ["LedgerTransfer", "capabilities", "list_transfers", "status_summary"]
