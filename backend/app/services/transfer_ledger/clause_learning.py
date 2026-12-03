"""AI 条款学习（只学习已验证事实）。

严格区分：

* 交易达成时的条款（``transfer_clauses``）；
* 条款触发结果（``transfer_clause_outcomes``，当前存档未提供 → 不学习）；
* 最终实际支付（``transfer_payment_installments.paid_*``，未提供 → 不学习）。

学习结果只写入俱乐部画像，不回写 ``transfer_history``。
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import (
    ClubTransferProfile,
    Transfer,
    TransferClause,
    TransferClauseOutcome,
    TransferLedgerRun,
)
from ..currency import detection
from ..currency.constants import SUPPORTED_CURRENCIES, normalize_currency
from .constants import (
    LEARNING_ELIGIBLE_STATUS,
    LEARNING_ELIGIBLE_VERIFICATION,
)

READABLE_TERMS = frozenset({"READ_COMPLETE", "CONFIRMED_NONE"})


@dataclass
class ClubSideStats:
    """单个俱乐部作为买方或卖方的真实交易画像（来自账本，不依赖球员实例）。"""

    deals: int = 0
    completed: int = 0
    loans: int = 0
    free: int = 0
    fee_total_by_currency: dict[str, float] = field(default_factory=dict)
    fee_count_by_currency: dict[str, int] = field(default_factory=dict)
    amount_missing: int = 0
    currency_source_counts: Counter[str] = field(default_factory=Counter)
    ages: Counter[str] = field(default_factory=Counter)
    clause_types: Counter[str] = field(default_factory=Counter)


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
        "clause_types": dict(side.clause_types.most_common(20)),
    }


def _amount_currency(transfer: Transfer, profile_currency: str | None) -> tuple[str | None, str]:
    """账本金额的币种解释：行内币种优先，其次存档币种；都没有则不计入金额统计。"""
    code = normalize_currency(transfer.currency)
    if code in SUPPORTED_CURRENCIES and code != "UNKNOWN":
        return code, "row"
    if profile_currency:
        return profile_currency, "save_profile"
    return None, "unknown"


@dataclass
class ClubStructure:
    club_id: int
    transactions: int = 0
    clause_readable_transactions: int = 0
    with_installments: int = 0
    with_appearance_fee: int = 0
    with_international_fee: int = 0
    with_sell_on: int = 0
    installment_amounts: list[float] = field(default_factory=list)
    fixed_fees: list[float] = field(default_factory=list)


class ClauseOutcomeTracker:
    """统计已触发/已支付条款；没有真实记录时返回 0，绝不预测。"""

    def __init__(self, db: Session, fm_save_id: int) -> None:
        self.db = db
        self.fm_save_id = fm_save_id

    def summary(self) -> dict[str, object]:
        rows = list(
            self.db.scalars(
                select(TransferClauseOutcome).where(
                    TransferClauseOutcome.fm_save_id == self.fm_save_id
                )
            )
        )
        triggered = sum(1 for row in rows if row.trigger_status == "TRIGGERED")
        paid = sum(1 for row in rows if row.payment_status == "PAID")
        return {
            "outcomes": len(rows),
            "triggered": triggered,
            "paid": paid,
            "available": bool(rows),
            "note": (
                "当前存档未提供条款触发/支付结果；不得用预测值填充。"
                if not rows
                else None
            ),
        }


class TransferPaymentStructureAnalyzer:
    def analyze(self, structures: dict[int, ClubStructure]) -> dict[str, object]:
        total = sum(item.transactions for item in structures.values())
        with_installments = sum(item.with_installments for item in structures.values())
        fees = [fee for item in structures.values() for fee in item.fixed_fees]
        return {
            "transactions": total,
            "with_installments": with_installments,
            "installment_ratio": round(with_installments / total, 4) if total else None,
            "average_fixed_fee": round(sum(fees) / len(fees), 2) if fees else None,
            "fixed_fee_samples": len(fees),
        }


class ClubClausePreferenceLearner:
    def learn(self, structures: dict[int, ClubStructure]) -> dict[str, object]:
        output: dict[str, object] = {}
        for club_id, item in structures.items():
            denominator = item.clause_readable_transactions
            output[str(club_id)] = {
                "transactions": item.transactions,
                "clause_readable_transactions": denominator,
                "appearance_fee_rate": round(item.with_appearance_fee / denominator, 4)
                if denominator
                else None,
                "sell_on_rate": round(item.with_sell_on / denominator, 4) if denominator else None,
                "installment_rate": round(item.with_installments / denominator, 4)
                if denominator
                else None,
                "sample_warning": (
                    "样本不足" if denominator < 3 else None
                ),
            }
        return output


class TransferNegotiationPatternLearner:
    def learn(self, combinations: Counter[str]) -> dict[str, object]:
        total = sum(combinations.values())
        return {
            "combinations": dict(combinations.most_common(20)),
            "total_transactions_with_clauses": total,
        }


class TransferClauseLearningEngine:
    """一次增量学习：只读取 VERIFIED + COMPLETED 且条款状态可判定的记录。"""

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
        clauses_by_transfer: dict[int, list[TransferClause]] = defaultdict(list)
        if transfers:
            ids = [row.id for row in transfers]
            for start in range(0, len(ids), 500):
                chunk = ids[start : start + 500]
                for clause in self.db.scalars(
                    select(TransferClause).where(
                        TransferClause.fm_save_id == self.fm_save_id,
                        TransferClause.transfer_id.in_(chunk),
                    )
                ):
                    clauses_by_transfer[clause.transfer_id].append(clause)

        structures: dict[int, ClubStructure] = {}
        combinations: Counter[str] = Counter()
        for transfer in transfers:
            club_id = transfer.to_club_id
            if club_id is None:
                continue
            item = structures.setdefault(club_id, ClubStructure(club_id=club_id))
            item.transactions += 1
            if transfer.base_fee:
                item.fixed_fees.append(float(transfer.base_fee))
            clauses = clauses_by_transfer.get(transfer.id, [])
            types = sorted({clause.clause_type for clause in clauses})
            if transfer.terms_status in READABLE_TERMS:
                item.clause_readable_transactions += 1
                if transfer.terms_status == "CONFIRMED_NONE":
                    combinations["NO_CLAUSE"] += 1
                if "INSTALLMENT" in types:
                    item.with_installments += 1
                    item.installment_amounts.extend(
                        float(clause.amount)
                        for clause in clauses
                        if clause.clause_type == "INSTALLMENT" and clause.amount is not None
                    )
                if "APPEARANCE_FEE" in types:
                    item.with_appearance_fee += 1
                if "INTERNATIONAL_APPEARANCE_FEE" in types:
                    item.with_international_fee += 1
                if "SELL_ON_PROFIT_PERCENT" in types:
                    item.with_sell_on += 1
                if types:
                    combinations["+".join(types)] += 1

        sides = self._learn_sides(transfers, clauses_by_transfer)
        payment = TransferPaymentStructureAnalyzer().analyze(structures)
        preferences = ClubClausePreferenceLearner().learn(structures)
        patterns = TransferNegotiationPatternLearner().learn(combinations)
        outcomes = ClauseOutcomeTracker(self.db, self.fm_save_id).summary()

        self._persist(structures, sides, preferences, payment, patterns, outcomes)
        return {
            "verified_completed_transactions": len(transfers),
            "clubs_with_profile": len(set(structures) | set(sides["buyer"]) | set(sides["seller"])),
            "bidirectional_clubs": {
                "buyers": len(sides["buyer"]),
                "sellers": len(sides["seller"]),
            },
            "payment_structure": payment,
            "negotiation_patterns": patterns,
            "outcomes": outcomes,
            "evidence_class": "REAL_FACT",
            "algorithm_version": "v4.5.3-r1",
        }

    def _learn_sides(
        self,
        transfers: list[Transfer],
        clauses_by_transfer: dict[int, list[TransferClause]],
    ) -> dict[str, dict[int, ClubSideStats]]:
        """按买方/卖方分别累计真实账本画像；未知币种不并入任何币种金额。"""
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
                for clause in clauses_by_transfer.get(transfer.id, []):
                    item.clause_types[str(clause.clause_type)] += 1
        return sides

    def _persist(
        self,
        structures: dict[int, ClubStructure],
        sides: dict[str, dict[int, ClubSideStats]],
        preferences: dict[str, object],
        payment: dict[str, object],
        patterns: dict[str, object],
        outcomes: dict[str, object],
    ) -> None:
        club_ids = set(structures) | set(sides["buyer"]) | set(sides["seller"])
        for club_id in sorted(club_ids):
            item = structures.get(club_id)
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
            if item is not None:
                stats["clause_learning"] = {
                    "transactions": item.transactions,
                    "clause_readable_transactions": item.clause_readable_transactions,
                    "with_installments": item.with_installments,
                    "with_appearance_fee": item.with_appearance_fee,
                    "with_international_fee": item.with_international_fee,
                    "with_sell_on": item.with_sell_on,
                    "club_preferences": preferences.get(str(club_id)),
                    "payment_structure": payment,
                    "pattern": patterns,
                    "outcomes": outcomes,
                    "algorithm_version": "v4.5.3-r1",
                }
            # V4.5.5：买方/卖方双向画像直接来自真实账本；金额按币种分开，
            # 未识别币种的金额只计数不合并，避免把 UNKNOWN 当成 EUR。
            stats["ledger_bidirectional"] = {
                "buyer": _side_payload(sides["buyer"].get(club_id)),
                "seller": _side_payload(sides["seller"].get(club_id)),
                "sample_size": max(
                    sides["buyer"].get(club_id, ClubSideStats()).deals,
                    sides["seller"].get(club_id, ClubSideStats()).deals,
                ),
                "event_type": "LEDGER_COMPLETED",
                "algorithm_version": "v4.5.5",
            }
            profile.stats_json = json.dumps(stats, ensure_ascii=False)
            profile.sample_size = max(
                profile.sample_size or 0,
                item.transactions if item is not None else 0,
                stats["ledger_bidirectional"]["sample_size"],
            )
        self.db.flush()


def latest_run(db: Session, fm_save_id: int) -> TransferLedgerRun | None:
    return db.scalar(
        select(TransferLedgerRun)
        .where(TransferLedgerRun.fm_save_id == fm_save_id)
        .order_by(TransferLedgerRun.id.desc())
    )
