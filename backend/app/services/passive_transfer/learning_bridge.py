"""V4.5.3 交易事件 → AI 学习桥。

只有同时满足以下条件的事件才允许进入学习库：

* ``transaction_status`` ∈ {COMPLETED, LOANED}
* ``verification_status == VERIFIED``
* ``transfer_type`` ∈ {permanent, loan, free}（否则无法确定成交类型，不能计入统计）
* 能解析到本存档的 ``PlayerInstance``（身份不明的事件不进入统计）

入库后调用既有 ``transfer_learning.process_incremental``，由原有引擎负责
事件去重、俱乐部画像与市场统计；本模块不重复实现统计逻辑，也不回写事实库。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import (
    Club,
    FmSave,
    GlobalTransferEvent,
    PlayerInstance,
    Transfer,
)
from .event_capture import COMPLETED, LOANED

ELIGIBLE_STATUSES = frozenset({COMPLETED, LOANED})
ELIGIBLE_TYPES = frozenset({"permanent", "loan", "free"})


def _season(game_date: date | None) -> str | None:
    if game_date is None:
        return None
    start = game_date.year if game_date.month >= 7 else game_date.year - 1
    return f"{start}/{str(start + 1)[-2:]}"


def bridge_verified_events(
    db: Session,
    *,
    fm_save_id: int,
    game_date: date | None,
    trigger_learning: bool = True,
) -> dict[str, Any]:
    save = db.get(FmSave, fm_save_id)
    if save is None:
        return {"status": "SKIPPED", "reason": "save_not_found"}

    events = list(
        db.scalars(
            select(GlobalTransferEvent).where(
                GlobalTransferEvent.fm_save_id == fm_save_id,
                GlobalTransferEvent.transaction_status.in_(tuple(ELIGIBLE_STATUSES)),
                GlobalTransferEvent.verification_status == "VERIFIED",
            )
        )
    )
    written = 0
    skipped_no_instance = 0
    skipped_no_type = 0
    skipped_no_date = 0
    club_cache: dict[str, int | None] = {}

    def _club_id(uid: str | None) -> int | None:
        if not uid:
            return None
        if uid not in club_cache:
            club_cache[uid] = db.scalar(
                select(Club.id).where(Club.fm_save_id == fm_save_id, Club.uid == uid)
            )
        return club_cache[uid]

    for event in events:
        if event.transfer_type not in ELIGIBLE_TYPES:
            skipped_no_type += 1
            continue
        if event.transfer_date is None:
            skipped_no_date += 1
            continue
        instance = None
        if event.player_uid:
            instance = db.scalar(
                select(PlayerInstance)
                .where(
                    PlayerInstance.fm_save_id == fm_save_id,
                    PlayerInstance.save_local_uid == event.player_uid,
                )
                .order_by(PlayerInstance.uid_occurrence.asc())
            )
        if instance is None:
            skipped_no_instance += 1
            continue
        source_record_id = "passive:" + event.transfer_event_id
        existing = db.scalar(
            select(Transfer.id).where(
                Transfer.fm_save_id == fm_save_id,
                Transfer.source_record_id == source_record_id,
            )
        )
        if existing is not None:
            continue
        db.add(
            Transfer(
                fm_save_id=fm_save_id,
                import_job_id=None,
                source_record_id=source_record_id,
                player_instance_id=instance.id,
                player_name=event.player_name_original or event.player_name_chinese or "UNKNOWN",
                from_club_id=_club_id(event.source_club_uid),
                to_club_id=_club_id(event.destination_club_uid),
                from_club_name=event.source_club_name,
                to_club_name=event.destination_club_name,
                transfer_type=event.transfer_type,
                status="completed",
                transfer_date=event.transfer_date,
                season=_season(event.transfer_date),
                # V4.5.5：缺失币种保持 UNKNOWN，绝不默认 EUR；未知币种不进入跨币种比较。
                currency=event.currency or "UNKNOWN",
                base_fee=event.transfer_fee_original,
                fee_paid=event.transfer_fee_original,
                addons_potential=event.add_ons,
                effective_fee=event.normalized_fee,
                player_age_at_transfer=None,
                player_ca_at_transfer=None,
                player_pa_at_transfer=None,
                contract_remaining_months=None,
                source="passive_sync",
                confidence=1.0,
                announcement_date=event.announcement_date,
                effective_date=event.effective_date,
                sell_on_clause_pct=event.sell_on_clause,
                wage_contribution=event.wage_contribution,
                loan_fee=event.loan_fee,
                raw_payload_json="{}",
            )
        )
        written += 1
    db.flush()

    learning: dict[str, Any] | None = None
    if trigger_learning and written:
        try:
            from .. import transfer_learning

            learning = transfer_learning.process_incremental(db, fm_save_id, force=True)
        except Exception as exc:  # noqa: BLE001 - 学习失败不能回滚已经验证的事实
            learning = {"status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}

    return {
        "status": "OK",
        "eligible_events": len(events),
        "written_transfers": written,
        "skipped_no_player_instance": skipped_no_instance,
        "skipped_no_transfer_type": skipped_no_type,
        "skipped_no_date": skipped_no_date,
        "learning": learning,
        "game_date": game_date.isoformat() if game_date else None,
    }
