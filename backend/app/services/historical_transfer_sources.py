"""V6.2 历史转会数据源适配层：fmsave ``finances()`` + ``player_season_history()``。

这两个 reader 提供项目此前**未使用**的真实存档事实，已在布莱顿 / 埃弗顿两个
真实存档上实测（见 ``docs/v6.2/``）：

1. ``save.finances()`` → :class:`FinanceMonth`：俱乐部**月度**净转会额
   （``net_transfers``），是真实的历史成交金额，但粒度是「俱乐部月度聚合」；
2. ``save.player_season_history()`` → :class:`PlayerSeasonHistory`：球员**逐赛季**
   所属俱乐部，是真实的历史球员流动。

严格边界（任务书 §7 / §16）：

* ``net_transfers`` 是聚合口径（``granularity=AGGREGATE``），**绝不冒充逐笔成交价**；
* 球员赛季俱乐部只证明「球员某赛季在该俱乐部」，**没有逐笔日期、卖方、费用**，
  不得升级为已完成的付费转会；
* 币种 = 存档基础货币（英格兰档 = GBP），由调用方显式传入 ``base_currency``，
  不凭 ``£/€/$`` 符号猜测；
* 未知金额保留 ``NULL``，绝不写 0 冒充已知。

只读、不写存档、不访问游戏界面、不读进程内存。所有入库函数幂等。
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

from ..models import Club, ClubTransferAmountMonth, PlayerSeasonClub

SOURCE_FINANCE_MONTH = "fmsave_finance_month"
SOURCE_SEASON_HISTORY = "fmsave_player_season_history"

#: 金额口径：俱乐部月度净额，非逐笔成交价。
GRANULARITY_AGGREGATE = "AGGREGATE"

#: 证据等级。俱乐部月度净额来自 fmsave 结构读取、未经游戏内逐笔对照，标记 PARTIAL。
VERIFICATION = "PARTIALLY_VERIFIED"

#: 净转会额字段语义（与 fmsave FinanceMonth.net_transfers 文档一致）：正数 = 净支出。
_NET_TRANSFERS_NOTE = "net_transfers: positive = net spend (aggregate monthly club transfer flow)"


def _sha(digest_len: int, *parts: Any) -> str:
    basis = "|".join("" if part is None else str(part) for part in parts)
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:digest_len]


def _as_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _as_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text or None


@dataclass(frozen=True, slots=True)
class ClubFinanceMonthRecord:
    """一条俱乐部月度净转会额事实。金额一律为存档基础货币的整数单位。"""

    club_uid: str | None
    club_name: str | None
    month: date
    net_transfers: int | None
    balance: int | None
    income_excluding_transfers: int | None
    expenditure_excluding_transfers: int | None
    total_income: int | None
    total_expenditure: int | None
    currency: str
    granularity: str
    source: str
    source_record_id: str
    raw_payload_hash: str
    raw_payload_json: str
    verification_status: str


@dataclass(frozen=True, slots=True)
class PlayerSeasonClubRecord:
    """一条球员赛季所属俱乐部事实。无逐笔日期、卖方、费用。"""

    player_uid: str | None
    player_name: str | None
    club_uid: str | None
    club_name: str | None
    season_year: int | None
    source: str
    source_record_id: str
    raw_payload_hash: str
    raw_payload_json: str
    verification_status: str


def _finance_record(
    row: Any, *, currency: str, game_date: date | None
) -> ClubFinanceMonthRecord | None:
    month = getattr(row, "month", None)
    if month is None:
        return None
    if isinstance(month, date):
        month_date = month
    else:
        month_date = date.fromordinal(month.toordinal()) if hasattr(month, "toordinal") else None
    if month_date is None:
        return None
    club_uid = _as_str(getattr(row, "club_uid", None))
    club_name = _as_str(getattr(row, "club_name", None))
    net_transfers = _as_int(getattr(row, "net_transfers", None))
    source_record_id = f"fm-{_sha(24, club_uid, month_date.isoformat())}"
    raw_payload = {
        "club_uid": club_uid,
        "club_name": club_name,
        "month": month_date.isoformat(),
        "net_transfers": net_transfers,
        "balance": _as_int(getattr(row, "balance", None)),
        "income_excluding_transfers": _as_int(getattr(row, "income_excluding_transfers", None)),
        "expenditure_excluding_transfers": _as_int(
            getattr(row, "expenditure_excluding_transfers", None)
        ),
        "total_income": _as_int(getattr(row, "total_income", None)),
        "total_expenditure": _as_int(getattr(row, "total_expenditure", None)),
        "currency": currency,
        "granularity": GRANULARITY_AGGREGATE,
        "note": _NET_TRANSFERS_NOTE,
        "game_date": game_date.isoformat() if game_date else None,
    }
    payload_hash = hashlib.sha256(
        json.dumps(raw_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:40]
    return ClubFinanceMonthRecord(
        club_uid=club_uid,
        club_name=club_name,
        month=month_date,
        net_transfers=net_transfers,
        balance=_as_int(getattr(row, "balance", None)),
        income_excluding_transfers=_as_int(getattr(row, "income_excluding_transfers", None)),
        expenditure_excluding_transfers=_as_int(
            getattr(row, "expenditure_excluding_transfers", None)
        ),
        total_income=_as_int(getattr(row, "total_income", None)),
        total_expenditure=_as_int(getattr(row, "total_expenditure", None)),
        currency=currency,
        granularity=GRANULARITY_AGGREGATE,
        source=SOURCE_FINANCE_MONTH,
        source_record_id=source_record_id,
        raw_payload_hash=payload_hash,
        raw_payload_json=json.dumps(raw_payload, sort_keys=True, ensure_ascii=False),
        verification_status=VERIFICATION,
    )


def _season_record(row: Any, *, game_date: date | None) -> PlayerSeasonClubRecord | None:
    player_uid = _as_str(getattr(row, "player_uid", None))
    club_uid = _as_str(getattr(row, "club_uid", None))
    season_year = _as_int(getattr(row, "season_year", None))
    if player_uid is None and season_year is None:
        return None
    player_name = _as_str(getattr(row, "player_name", None))
    club_name = _as_str(getattr(row, "club_name", None))
    source_record_id = f"sh-{_sha(24, player_uid, season_year, club_uid)}"
    raw_payload = {
        "player_uid": player_uid,
        "player_name": player_name,
        "club_uid": club_uid,
        "club_name": club_name,
        "season_year": season_year,
        "appearances": _as_int(getattr(row, "rated_appearances", None)),
        "starts": _as_int(getattr(row, "starts", None)),
        "goals": _as_int(getattr(row, "goals", None)),
        "assists": _as_int(getattr(row, "assists", None)),
        "note": "player season club only; no per-transfer date/seller/fee",
        "game_date": game_date.isoformat() if game_date else None,
    }
    payload_hash = hashlib.sha256(
        json.dumps(raw_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:40]
    return PlayerSeasonClubRecord(
        player_uid=player_uid,
        player_name=player_name,
        club_uid=club_uid,
        club_name=club_name,
        season_year=season_year,
        source=SOURCE_SEASON_HISTORY,
        source_record_id=source_record_id,
        raw_payload_hash=payload_hash,
        raw_payload_json=json.dumps(raw_payload, sort_keys=True, ensure_ascii=False),
        verification_status=VERIFICATION,
    )


def collect_finance_months(
    save: Any, *, currency: str = "GBP", game_date: date | None = None
) -> list[ClubFinanceMonthRecord]:
    """纯函数：把 fmsave ``Save.finances()`` 转成俱乐部月度净转会额记录。"""
    records: list[ClubFinanceMonthRecord] = []
    seen: set[str] = set()
    for row in save.finances():
        record = _finance_record(row, currency=currency, game_date=game_date)
        if record is None or record.source_record_id in seen:
            continue
        seen.add(record.source_record_id)
        records.append(record)
    return records


def collect_player_season_history(
    save: Any, *, game_date: date | None = None
) -> list[PlayerSeasonClubRecord]:
    """纯函数：把 fmsave ``Save.player_season_history()`` 转成球员赛季俱乐部记录。"""
    records: list[PlayerSeasonClubRecord] = []
    seen: set[str] = set()
    for row in save.player_season_history():
        record = _season_record(row, game_date=game_date)
        if record is None or record.source_record_id in seen:
            continue
        seen.add(record.source_record_id)
        records.append(record)
    return records


def _open_save(save_path: str | Path):
    import fmsave

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return fmsave.open(str(save_path), strict=False)


def read_finance_months(
    save_path: str | Path, *, currency: str = "GBP", game_date: date | None = None
) -> list[ClubFinanceMonthRecord]:
    save = _open_save(save_path)
    try:
        return collect_finance_months(save, currency=currency, game_date=game_date)
    finally:
        save.close()


def read_player_season_history(
    save_path: str | Path, *, game_date: date | None = None
) -> list[PlayerSeasonClubRecord]:
    save = _open_save(save_path)
    try:
        return collect_player_season_history(save, game_date=game_date)
    finally:
        save.close()


def import_club_finance_history(
    session: Session,
    *,
    fm_save_id: int,
    save_path: str | Path,
    currency: str = "GBP",
    game_date: date | None = None,
) -> dict[str, int]:
    """把俱乐部月度净转会额写入 ``club_transfer_amount_months``，幂等。"""
    known = set(
        session.execute(
            select(ClubTransferAmountMonth.source_record_id).where(
                ClubTransferAmountMonth.fm_save_id == fm_save_id,
                ClubTransferAmountMonth.source == SOURCE_FINANCE_MONTH,
            )
        ).scalars()
    )
    club_rows = session.execute(
        select(Club.uid, Club.id).where(Club.fm_save_id == fm_save_id)
    ).all()
    club_by_uid = {str(uid): cid for uid, cid in club_rows if uid}

    created = existing = 0
    pending: list[ClubTransferAmountMonth] = []
    for record in read_finance_months(save_path, currency=currency, game_date=game_date):
        if record.source_record_id in known:
            existing += 1
            continue
        pending.append(
            ClubTransferAmountMonth(
                fm_save_id=fm_save_id,
                club_id=club_by_uid.get(record.club_uid or ""),
                club_uid=record.club_uid,
                club_name=record.club_name,
                month=record.month,
                net_transfers=record.net_transfers,
                balance=record.balance,
                income_excluding_transfers=record.income_excluding_transfers,
                expenditure_excluding_transfers=record.expenditure_excluding_transfers,
                total_income=record.total_income,
                total_expenditure=record.total_expenditure,
                currency=record.currency,
                granularity=record.granularity,
                source=record.source,
                source_record_id=record.source_record_id,
                raw_payload_hash=record.raw_payload_hash,
                verification_status=record.verification_status,
                game_date=game_date,
                raw_payload_json=record.raw_payload_json,
            )
        )
        known.add(record.source_record_id)
        created += 1
        if len(pending) >= 1000:
            session.add_all(pending)
            session.flush()
            pending.clear()
    if pending:
        session.add_all(pending)
        session.flush()
    return {"created": created, "existing": existing}


def import_player_season_history(
    session: Session,
    *,
    fm_save_id: int,
    save_path: str | Path,
    game_date: date | None = None,
) -> dict[str, int]:
    """把球员赛季俱乐部写入 ``player_season_club_history``，幂等。"""
    known = set(
        session.execute(
            select(PlayerSeasonClub.source_record_id).where(
                PlayerSeasonClub.fm_save_id == fm_save_id,
                PlayerSeasonClub.source == SOURCE_SEASON_HISTORY,
            )
        ).scalars()
    )
    club_rows = session.execute(
        select(Club.uid, Club.id).where(Club.fm_save_id == fm_save_id)
    ).all()
    club_by_uid = {str(uid): cid for uid, cid in club_rows if uid}

    created = existing = 0
    pending: list[PlayerSeasonClub] = []
    for record in read_player_season_history(save_path, game_date=game_date):
        if record.source_record_id in known:
            existing += 1
            continue
        pending.append(
            PlayerSeasonClub(
                fm_save_id=fm_save_id,
                player_uid=record.player_uid,
                player_name=record.player_name,
                club_id=club_by_uid.get(record.club_uid or ""),
                club_uid=record.club_uid,
                club_name=record.club_name,
                season_year=record.season_year,
                source=record.source,
                source_record_id=record.source_record_id,
                raw_payload_hash=record.raw_payload_hash,
                verification_status=record.verification_status,
                game_date=game_date,
                raw_payload_json=record.raw_payload_json,
            )
        )
        known.add(record.source_record_id)
        created += 1
        if len(pending) >= 1000:
            session.add_all(pending)
            session.flush()
            pending.clear()
    if pending:
        session.add_all(pending)
        session.flush()
    return {"created": created, "existing": existing}


#: 供状态接口与文档使用的能力声明（真实存档实测，见 docs/v6.2/）。
HISTORICAL_SOURCE_CAPABILITIES: dict[str, dict[str, str]] = {
    "fmsave_finance_month": {
        "club_monthly_net_transfers": "VERIFIED",
        "per_transfer_fee": "UNSUPPORTED",
        "currency": "PARTIALLY_VERIFIED",  # 基础货币，英格兰档=GBP
        "granularity": "AGGREGATE",
    },
    "fmsave_player_season_history": {
        "player_season_club": "VERIFIED",
        "per_transfer_fee": "UNSUPPORTED",
        "seller": "UNSUPPORTED",
        "transfer_date": "UNSUPPORTED",
    },
}
