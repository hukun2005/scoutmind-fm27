"""V6.6 账本交易行为学习（历史条款 AI 学习已完全停用）。

本模块只从本存档已验证完成的真实交易统计**交易行为**：

* 双方交易笔数 / 完成数；
* 租借、自由转会次数；
* 按币种拆分的金额与笔数、缺失金额计数；
* 成交球员年龄分布。

V6.6 产品决策后：

* 不再读取或统计 ``TransferClause``；
* 不再生成条款学习画像、条款偏好、条款组合、付款结构比例或条款学习置信度；
* 不再写入 ``ClubTransferProfile.stats_json["clause_learning"]``；
* 历史 ``clause_learning`` 数据保留在数据库中，仅用于审计与历史查询，不再更新。

价格学习、交易行为学习与俱乐部策略学习不受本模块影响。
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import ClubTransferProfile, Transfer, TransferLedgerRun
from ..currency import detection
from ..currency.constants import SUPPORTED_CURRENCIES, normalize_currency
from .constants import (
    LEARNING_ELIGIBLE_STATUS,
    LEARNING_ELIGIBLE_VERIFICATION,
)

#: V6.6 起条款学习关闭；保留常量供 API / 测试断言使用。
CLAUSE_LEARNING_ENABLED = False
CLAUSE_LEARNING_STATUS = "DISABLED"


@dataclass
class ClubSideStats:
    """单个俱乐部作为买方或卖方的真实交易行为画像（不依赖球员实例，也不含条款）。"""

    deals: int = 0
    completed: int = 0
    loans: int = 0
    free: int = 0
    fee_total_by_currency: dict[str, float] = field(default_factory=dict)
    fee_count_by_currency: dict[str, int] = field(default_factory=dict)
    amount_missing: int = 0
    currency_source_counts: Counter[str] = field(default_factory=Counter)
    ages: Counter[str] = field(default_factory=Counter)


def _side_payload(side: ClubSideStats | None) -> dict[str, object]:
    if side is None:
        return {"deals": 0}
    averages = {
        code: round(total / max(1, int(side.fee_count_by_currency.get(code, 0))), 2)
        for code, total in side.fee_total_by_currency.items()
    }
    return {
        "deals": side.deals,
        "completed": side.completed,
        "loans": side.loans,
        "free": side.free,
        "fee_total_by_currency": side.fee_total_by_currency,
        "fee_average_by_currency": averages,
        "amount_missing": side.amount_missing,
        "currency_source_counts": dict(side.currency_source_counts),
        "ages": dict(side.ages.most_common(20)),
    }


def _amount_currency(transfer: Transfer, profile_currency: str | None) -> tuple[str | None, str]:
    """账本金额的币种解释：行内币种优先，其次存档币种；都没有则不计入金额统计。"""
    code = normalize_currency(transfer.currency)
    if code in SUPPORTED_CURRENCIES and code != "UNKNOWN":
        return code, "row"
    if profile_currency:
        return profile_currency, "save_profile"
    return None, "unknown"


class LedgerBehaviorLearningEngine:
    """一次增量学习：只读取 VERIFIED + COMPLETED 的交易行为，不读取任何条款。"""

    def __init__(self, db: Session, fm_save_id: int) -> None:
        self.db = db
        self.fm_save_id = fm_save_id

    def run(self) -> dict[str, object]:
        transfers = list(
            self.db.scalars(
                select(Transfer).where(
                    Transfer.fm_save_id == self.fm_save_id,
                    Transfer.verification_status == LEARNING_ELIGIBLE_VERIFICATION,
                    Transfer.status == LEARNING_ELIGIBLE_STATUS,
                )
            )
        )
        sides = self._learn_sides(transfers)
        self._persist(sides)
        return {
            "clause_learning": CLAUSE_LEARNING_STATUS,
            "verified_completed_transactions": len(transfers),
            "bidirectional_clubs": {
                "buyers": len(sides["buyer"]),
                "sellers": len(sides["seller"]),
            },
            "evidence_class": "REAL_FACT",
            "algorithm_version": "v6.6-ledger-sides",
        }

    def _learn_sides(self, transfers: list[Transfer]) -> dict[str, dict[int, ClubSideStats]]:
        """按买方/卖方分别累计真实账本行为；未知币种不并入任何币种金额。"""
        profile_currency = detection.resolved_currency(self.db, self.fm_save_id).get("currency")
        sides: dict[str, dict[int, ClubSideStats]] = {"buyer": {}, "seller": {}}
        for transfer in transfers:
            currency, currency_source = _amount_currency(transfer, profile_currency)
            ledger_type = (transfer.transfer_type or "").strip().lower()
            for side, club_id in (
                ("buyer", transfer.to_club_id),
                ("seller", transfer.from_club_id),
            ):
                if club_id is None:
                    continue
                item = sides[side].setdefault(int(club_id), ClubSideStats())
                item.deals += 1
                if transfer.status == "completed":
                    item.completed += 1
                if ledger_type == "loan":
                    item.loans += 1
                elif ledger_type == "free":
                    item.free += 1
                amount = transfer.base_fee
                if amount is not None:
                    if currency:
                        item.fee_total_by_currency[currency] = round(
                            item.fee_total_by_currency.get(currency, 0.0) + float(amount), 2
                        )
                        item.fee_count_by_currency[currency] = (
                            item.fee_count_by_currency.get(currency, 0) + 1
                        )
                        item.currency_source_counts[currency_source] += 1
                    else:
                        item.amount_missing += 1
                if transfer.player_age_at_transfer is not None:
                    item.ages[str(int(transfer.player_age_at_transfer))] += 1
        return sides

    def _persist(self, sides: dict[str, dict[int, ClubSideStats]]) -> None:
        club_ids = set(sides["buyer"]) | set(sides["seller"])
        for club_id in sorted(club_ids):
            profile = self.db.scalar(
                select(ClubTransferProfile).where(
                    ClubTransferProfile.fm_save_id == self.fm_save_id,
                    ClubTransferProfile.club_id == club_id,
                )
            )
            if profile is None:
                profile = ClubTransferProfile(
                    fm_save_id=self.fm_save_id, club_id=club_id, priority="global"
                )
                self.db.add(profile)
            stats = json.loads(profile.stats_json or "{}")
            # V4.5.5：买方/卖方双向画像直接来自真实账本；金额按币种分开，
            # 未识别币种的金额只计数不合并，避免把 UNKNOWN 当成 EUR。
            # V6.6：不再写入任何条款字段（clause_learning / clause_types / 条款比例）。
            stats["ledger_bidirectional"] = {
                "buyer": _side_payload(sides["buyer"].get(club_id)),
                "seller": _side_payload(sides["seller"].get(club_id)),
                "sample_size": max(
                    sides["buyer"].get(club_id, ClubSideStats()).deals,
                    sides["seller"].get(club_id, ClubSideStats()).deals,
                ),
                "event_type": "LEDGER_COMPLETED",
                "clause_learning": CLAUSE_LEARNING_STATUS,
                "algorithm_version": "v6.6-ledger-sides",
            }
            profile.stats_json = json.dumps(stats, ensure_ascii=False)
            profile.sample_size = max(
                profile.sample_size or 0,
                stats["ledger_bidirectional"]["sample_size"],
            )
        self.db.flush()


def latest_run(db: Session, fm_save_id: int) -> TransferLedgerRun | None:
    return db.scalar(
        select(TransferLedgerRun)
        .where(TransferLedgerRun.fm_save_id == fm_save_id)
        .order_by(TransferLedgerRun.id.desc())
    )
