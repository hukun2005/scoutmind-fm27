"""从存档球员加盟日期恢复历史窗口内的俱乐部注册变更。

FM27 的 ``transfer_man`` 只保留当前/未来转会账本；已结束窗口没有可读的原始成交行。
``players.club_join_date`` 是存档内真实字段：它记录每名球员加入当前俱乐部的日期。
本模块把落在这类窗口内的加盟事件作为 **PARTIALLY_VERIFIED** 的注册变更事实导入，
不补造转会费、转会类型或卖方，也绝不把注册变更升级为已完成的付费转会。

数据边界：
- 提供：球员、买方俱乐部、加盟日期、是否租借（有明确 loan_start 时）。
- 不提供：卖方、固定费用、浮动条款、分期、买断条款。
- 学习准入：False；只有未来获得费用/类型证据并重新验证后才允许进入金额学习。
"""

from __future__ import annotations

import hashlib
import json
import warnings
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Club, Transfer

SOURCE = "fm27_club_join"
VERIFICATION = "PARTIALLY_VERIFIED"
MAX_AGE = 45
_WINDOW_MAX_DAYS = 120


@dataclass(frozen=True, slots=True)
class RegistrationMove:
    player_uid: str
    player_name: str
    to_club_uid: str | None
    to_club_name: str | None
    move_date: date
    move_type: str
    window_type: str
    season_id: str
    loan_from_club_name: str | None = None

    @property
    def source_record_id(self) -> str:
        raw = f"cj|{self.player_uid}|{self.move_date.isoformat()}|{self.to_club_uid or ''}"
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
        return f"cj-{digest}"


@dataclass(frozen=True, slots=True)
class RegistrationWindow:
    window_type: str
    season_id: str
    start_date: date
    end_date: date


def collect_moves_from_players(
    players: Iterable[Any], windows: list[RegistrationWindow], *, max_age: int = MAX_AGE
) -> list[RegistrationMove]:
    """纯函数：把 fmsave Player 序列转换为窗口内的注册变更。"""
    moves: list[RegistrationMove] = []
    seen: set[str] = set()
    for player in players:
        joined = getattr(player, "club_join_date", None)
        if not joined or not getattr(player, "club_name", None):
            continue
        age = getattr(player, "age", None)
        if age is not None and age > max_age:
            continue
        for window in windows:
            if not (window.start_date <= joined <= window.end_date):
                continue
            move_type = "UNKNOWN"
            loan_from = None
            if getattr(player, "on_loan", False):
                loan_start = getattr(player, "loan_start", None)
                if loan_start is None or loan_start == joined:
                    move_type = "LOAN"
                    loan_from = getattr(player, "loan_parent_club_name", None)
            move = RegistrationMove(
                player_uid=str(getattr(player, "uid", "")),
                player_name=str(getattr(player, "name", "") or ""),
                to_club_uid=_str_or_none(getattr(player, "club_uid", None)),
                to_club_name=str(getattr(player, "club_name", "") or "") or None,
                move_date=joined,
                move_type=move_type,
                window_type=window.window_type,
                season_id=window.season_id,
                loan_from_club_name=loan_from,
            )
            if not move.player_uid or len(move.player_name) < 1:
                continue
            if move.source_record_id in seen:
                continue
            seen.add(move.source_record_id)
            moves.append(move)
            break
    return moves


def collect_moves_from_save(
    save_path: str | Path, windows: list[RegistrationWindow]
) -> list[RegistrationMove]:
    import fmsave

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        save = fmsave.open(str(save_path), strict=False)
    try:
        return collect_moves_from_players(save.players(), windows)
    finally:
        save.close()


def import_registration_history(
    session: Session,
    *,
    fm_save_id: int,
    save_path: str | Path,
    windows: list[RegistrationWindow],
    game_date: date | None,
) -> dict[str, int]:
    """把窗口内的加盟事件写入 ``transfer_history``，幂等且不进入金额学习。"""
    if not windows:
        return {"created": 0, "existing": 0, "duplicates": 0}
    known = session.execute(
        select(Transfer.source_record_id).where(
            Transfer.fm_save_id == fm_save_id, Transfer.source == SOURCE
        )
    ).scalars()
    existing_ids = set(known)
    club_rows = session.execute(
        select(Club.uid, Club.id).where(Club.fm_save_id == fm_save_id)
    ).all()
    club_by_uid = {str(uid): cid for uid, cid in club_rows if uid}
    ledger_keys = set(
        session.execute(
            select(Transfer.player_uid, Transfer.transfer_date).where(
                Transfer.fm_save_id == fm_save_id,
                Transfer.source == "fm27_transfer_man",
                Transfer.status == "completed",
            )
        ).all()
    )

    created = existing = duplicates = 0
    pending: list[Transfer] = []
    for move in collect_moves_from_save(save_path, windows):
        if move.source_record_id in existing_ids:
            existing += 1
            continue
        if (move.player_uid, move.move_date) in ledger_keys:
            duplicates += 1
            continue
        to_club_id = club_by_uid.get(move.to_club_uid or "")
        pending.append(
            Transfer(
                fm_save_id=fm_save_id,
                source_record_id=move.source_record_id,
                player_uid=move.player_uid,
                player_name=move.player_name,
                to_club_id=to_club_id,
                to_club_uid=move.to_club_uid,
                to_club_name=move.to_club_name,
                from_club_name=move.loan_from_club_name,
                transfer_type=move.move_type,
                status="completed",
                transfer_date=move.move_date,
                season=move.season_id,
                currency="UNKNOWN",
                base_fee=None,
                fee_paid=None,
                source=SOURCE,
                confidence=0.6,
                verification_status=VERIFICATION,
                learning_eligible=False,
                terms_status="UNKNOWN",
                game_date=game_date,
                raw_payload_json=json.dumps(
                    {
                        "evidence": "club_join_date",
                        "window_type": move.window_type,
                        "loan_from_club_name": move.loan_from_club_name,
                    },
                    ensure_ascii=False,
                ),
            )
        )
        existing_ids.add(move.source_record_id)
        created += 1
        if len(pending) >= 1000:
            session.add_all(pending)
            session.flush()
            pending.clear()
    if pending:
        session.add_all(pending)
        session.flush()
    return {"created": created, "existing": existing, "duplicates": duplicates}


def _str_or_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text or None
