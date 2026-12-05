"""V4.5.3 被动数据源：fmsave 只读事实读取。

本模块只做一件事：在**安全快照**上读取 fmsave 能提供的真实事实，并转成
:class:`TransferObservation`。它不访问游戏界面、不读取进程内存、不写存档。

能力边界（已在真实存档上实测，见 ``docs/v4.5.3/DATA_SOURCE_CAPABILITY_MATRIX.md``）：

* 全球俱乐部目录：``clubs`` 表（实测 32,452 家）；
* 全球球员：``players`` 表（实测 79,535 人）；
* 合同链：``contracts`` → ``chain``（实测 83,981 条链记录）；
* 报价：``transfer_offers`` / ``loan_offers`` **只覆盖执教俱乐部**；
* 合同链的俱乐部变更**没有**交易类型、没有转会费、没有独立交易证据，
  只能作为 ``OBSERVED_FACT`` 的“注册变更”候选，不能直接判定为已完成转会。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

SOURCE_CONTRACT_CHAIN = "fmsave_contract_chain"
SOURCE_TRANSFER_OFFER = "fmsave_transfer_offer"

#: 数据源能力分级（与任务书一致）。
VERIFIED = "VERIFIED"
PARTIALLY_VERIFIED = "PARTIALLY_VERIFIED"
UNVERIFIED = "UNVERIFIED"
UNSUPPORTED = "UNSUPPORTED"
BLOCKED = "BLOCKED"


@dataclass(frozen=True)
class TransferObservation:
    """一条来源观测。字段未知时必须为 ``None``，不得补造。"""

    source_type: str
    evidence_class: str
    player_uid: str | None
    player_name: str | None
    from_club_uid: str | None
    from_club_name: str | None
    to_club_uid: str | None
    to_club_name: str | None
    status: str
    transfer_type: str | None
    transfer_date: date | None
    fee: float | None
    currency: str | None
    confidence: str
    verification_status: str
    evidence_key: str
    payload: dict[str, Any] = field(default_factory=dict)

    @property
    def family(self) -> str:
        """用于双边识别的来源族：同一族内部不算双边。"""
        return self.source_type.split(":", 1)[0]


@dataclass
class SaveFacts:
    """一次快照读取的聚合结果。"""

    game_build: str | None
    game_date: date | None
    save_name: str | None
    clubs: dict[str, str]
    managed_club_uids: tuple[str, ...]
    managed_club_nation_id: int | None
    player_names: dict[str, str]
    observations: list[TransferObservation]
    stats: dict[str, Any]
    fingerprint: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "game_build": self.game_build,
            "game_date": self.game_date.isoformat() if self.game_date else None,
            "clubs": len(self.clubs),
            "managed_club_uids": list(self.managed_club_uids),
            "managed_club_nation_id": self.managed_club_nation_id,
            "players": len(self.player_names),
            "observations": len(self.observations),
            "stats": self.stats,
            "fingerprint": self.fingerprint,
        }


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _coded_label(value: Any) -> str | None:
    label = getattr(getattr(value, "label", None), "name", None)
    if label:
        return str(label)
    name = getattr(value, "name", None)
    return str(name) if name else None


def _evidence_key(*parts: Any) -> str:
    basis = "|".join("" if part is None else str(part) for part in parts)
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:40]


def read_save_facts(
    snapshot_path: Path,
    *,
    recent_days: int = 400,
    max_observations: int = 20000,
) -> SaveFacts:
    """只读读取一个存档快照。

    ``recent_days`` 只限制“注册变更”候选的窗口；俱乐部/球员目录仍完整统计。
    ``max_observations`` 是安全上限，防止异常存档把内存打满。
    """
    import fmsave

    save = fmsave.open(str(snapshot_path), strict=False)
    try:
        info = save.info
        game_date = _as_date(getattr(info, "game_date", None))
        cutoff = None
        if game_date is not None and recent_days > 0:
            cutoff = date.fromordinal(max(1, game_date.toordinal() - recent_days))

        clubs: dict[str, str] = {}
        club_nations: dict[str, int] = {}
        for club in save.clubs():
            uid = getattr(club, "uid", None)
            if uid is not None:
                key = str(int(uid))
                clubs[key] = getattr(club, "name", None) or ""
                nation_id = getattr(club, "nation_id", None)
                if nation_id is not None:
                    club_nations[key] = int(nation_id)

        managed: list[str] = []
        for item in save.managed_clubs():
            uid = getattr(item, "club_uid", None)
            if uid is not None:
                managed.append(str(int(uid)))
        managed_nation_id = club_nations.get(managed[0]) if managed else None

        player_names: dict[str, str] = {}
        for player in save.players():
            uid = getattr(player, "uid", None)
            if uid is not None:
                player_names[str(int(uid))] = getattr(player, "name", None) or ""

        observations: list[TransferObservation] = []
        contract_rows = 0
        chain_records = 0
        players_with_chain = 0
        club_change_records = 0
        recent_changes = 0
        future_changes = 0
        distinct_chain_clubs: set[str] = set()
        seen_keys: set[str] = set()

        for contract in save.contracts():
            contract_rows += 1
            chain = tuple(getattr(contract, "chain", ()) or ())
            if not chain:
                continue
            players_with_chain += 1
            chain_records += len(chain)
            player_uid_raw = getattr(contract, "player_uid", None)
            player_uid = str(int(player_uid_raw)) if player_uid_raw is not None else None
            player_name = getattr(contract, "player_name", None) or (
                player_names.get(player_uid) if player_uid else None
            )
            previous_club: str | None = None
            for record in chain:
                uid = getattr(record, "club_uid", None)
                club_uid = str(int(uid)) if uid is not None else None
                if club_uid is not None:
                    distinct_chain_clubs.add(club_uid)
                if club_uid is not None and previous_club is not None and club_uid != previous_club:
                    club_change_records += 1
                    start = _as_date(getattr(record, "start", None))
                    is_future = bool(game_date is not None and start is not None and start > game_date)
                    in_window = bool(
                        cutoff is None
                        or start is None
                        or (cutoff <= start and not is_future)
                    )
                    if is_future:
                        future_changes += 1
                    elif in_window:
                        recent_changes += 1
                    if in_window or is_future:
                        status = "AGREED" if is_future else "PENDING"
                        key = _evidence_key(
                            SOURCE_CONTRACT_CHAIN, player_uid, previous_club, club_uid, start
                        )
                        if key not in seen_keys and len(observations) < max_observations:
                            seen_keys.add(key)
                            observations.append(
                                TransferObservation(
                                    source_type=SOURCE_CONTRACT_CHAIN,
                                    evidence_class="OBSERVED_FACT",
                                    player_uid=player_uid,
                                    player_name=player_name,
                                    from_club_uid=previous_club,
                                    from_club_name=clubs.get(previous_club),
                                    to_club_uid=club_uid,
                                    to_club_name=clubs.get(club_uid),
                                    status=status,
                                    transfer_type=None,
                                    transfer_date=start,
                                    fee=None,
                                    currency=None,
                                    confidence="medium",
                                    verification_status="UNVERIFIED",
                                    evidence_key=key,
                                    payload={
                                        "rule": "contract_chain_registration_change",
                                        "start": start.isoformat() if start else None,
                                        "has_terms": bool(getattr(record, "has_terms", False)),
                                        "future": is_future,
                                        "note": "注册变更不等于已完成转会：无类型、无金额、无独立交易证据",
                                    },
                                )
                            )
                if club_uid is not None:
                    previous_club = club_uid

        offer_rows = 0
        for offer in save.transfer_offers():
            offer_rows += 1
            status_label = _coded_label(getattr(offer, "status", None))
            status = "OFFERED"
            if status_label and "CONTRACT" in status_label.upper():
                status = "AGREED"
            buyer_uid = getattr(offer, "buyer_club_uid", None)
            seller_uid = getattr(offer, "seller_club_uid", None)
            player_uid_raw = getattr(offer, "player_uid", None)
            player_uid = str(int(player_uid_raw)) if player_uid_raw is not None else None
            key = _evidence_key(
                SOURCE_TRANSFER_OFFER,
                getattr(offer, "id", None),
                player_uid,
                buyer_uid,
                seller_uid,
                getattr(offer, "fee", None),
            )
            if key in seen_keys:
                continue
            seen_keys.add(key)
            observations.append(
                TransferObservation(
                    source_type=SOURCE_TRANSFER_OFFER,
                    evidence_class="OBSERVED_FACT",
                    player_uid=player_uid,
                    player_name=getattr(offer, "player_name", None)
                    or (player_names.get(player_uid) if player_uid else None),
                    from_club_uid=str(int(seller_uid)) if seller_uid is not None else None,
                    from_club_name=getattr(offer, "seller_club_name", None),
                    to_club_uid=str(int(buyer_uid)) if buyer_uid is not None else None,
                    to_club_name=getattr(offer, "buyer_club_name", None),
                    status=status,
                    transfer_type=None,
                    transfer_date=_as_date(getattr(offer, "transfer_date", None)),
                    fee=float(getattr(offer, "fee", 0) or 0) if getattr(offer, "fee", None) else None,
                    currency=None,
                    confidence="medium",
                    verification_status="UNVERIFIED",
                    evidence_key=key,
                    payload={
                        "rule": "active_transfer_offer_managed_club",
                        "offer_status": status_label,
                        "submitted_on": (
                            _as_date(getattr(offer, "submitted_on", None)).isoformat()
                            if _as_date(getattr(offer, "submitted_on", None))
                            else None
                        ),
                        "has_installments": bool(getattr(offer, "installment_fees", ()) or ()),
                        "has_appearance_fees": bool(getattr(offer, "appearance_fees", ()) or ()),
                        "next_sale_profit_percent": getattr(offer, "next_sale_profit_percent", None),
                        "note": "fmsave 只提供涉及执教俱乐部的活跃报价，不提供全球报价",
                    },
                )
            )

        loan_offer_rows = 0
        for _ in save.loan_offers():
            loan_offer_rows += 1
        window_rows = 0
        for _ in save.transfer_windows():
            window_rows += 1

        fingerprint_basis = json.dumps(
            {
                "game_date": game_date.isoformat() if game_date else None,
                "build": getattr(info, "build", None),
                "observations": sorted(item.evidence_key for item in observations),
            },
            sort_keys=True,
        )
        fingerprint = hashlib.sha256(fingerprint_basis.encode("utf-8")).hexdigest()

        return SaveFacts(
            game_build=getattr(info, "build", None),
            game_date=game_date,
            save_name=getattr(info, "save_name", None),
            clubs=clubs,
            managed_club_uids=tuple(sorted(set(managed))),
            managed_club_nation_id=managed_nation_id,
            player_names=player_names,
            observations=observations,
            stats={
                "clubs": len(clubs),
                "players": len(player_names),
                "contracts": contract_rows,
                "players_with_chain": players_with_chain,
                "chain_records": chain_records,
                "chain_change_records": club_change_records,
                "distinct_chain_clubs": len(distinct_chain_clubs),
                "recent_change_observations": recent_changes,
                "future_change_observations": future_changes,
                "transfer_offers": offer_rows,
                "loan_offers": loan_offer_rows,
                "transfer_windows": window_rows,
                "observations_total": len(observations),
                "recent_days": recent_days,
            },
            fingerprint=fingerprint,
        )
    finally:
        try:
            save.close()
        except Exception:  # noqa: BLE001
            pass


#: 供状态接口与文档使用的能力声明：全部来自真实存档实测，不使用空白占位。
SOURCE_CAPABILITIES: dict[str, dict[str, str]] = {
    "fmsave": {
        "players": VERIFIED,
        "clubs": VERIFIED,
        "global_transfer_history": BLOCKED,
        "realtime_transfer_changes": PARTIALLY_VERIFIED,
        "transfer_fee": UNSUPPORTED,
    },
    "FMSuperScout": {
        "players": PARTIALLY_VERIFIED,
        "clubs": PARTIALLY_VERIFIED,
        "global_transfer_history": UNSUPPORTED,
        "realtime_transfer_changes": UNSUPPORTED,
        "transfer_fee": UNSUPPORTED,
    },
    "fm27_memory": {
        "players": UNVERIFIED,
        "clubs": UNVERIFIED,
        "global_transfer_history": BLOCKED,
        "realtime_transfer_changes": UNVERIFIED,
        "transfer_fee": UNSUPPORTED,
    },
    "game_page_capture": {
        "players": PARTIALLY_VERIFIED,
        "clubs": PARTIALLY_VERIFIED,
        "global_transfer_history": UNVERIFIED,
        "realtime_transfer_changes": UNVERIFIED,
        "transfer_fee": PARTIALLY_VERIFIED,
    },
}
