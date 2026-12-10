"""V6.6 条款学习关闭 + 规则化条款建议自动化验收。

覆盖任务书第九节：

* 条款学习引擎不再被自动/被动调度，不再写条款画像；
* 条款偏好评估不再写入新记录；
* 俱乐部策略画像与交易策略不再包含条款特征；
* 五种交易结构、三档方案在无历史条款样本时仍可生成；
* 历史条款变化不影响规则模板参数；
* 预算 / 身价 / 币种 / 未知金额边界正确，确定支出与潜在支出分离。
"""

from __future__ import annotations

import json
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Club,
    ClubTransferProfile,
    FmSave,
    LearningEvaluation,
    Player,
    PlayerInstance,
    PlayerSnapshot,
    Transfer,
    TransferClause,
)
from app.services import club_profiles, learning_evaluation, proposal_optimizer, transfer_strategy
from app.services.transfer_ledger import clause_learning


def _club(db: Session, save: FmSave, uid: str, name: str) -> Club:
    club = Club(fm_save_id=save.id, uid=uid, name=name)
    db.add(club)
    db.commit()
    return club


def _instance(
    db: Session,
    save: FmSave,
    *,
    club: Club,
    uid: str,
    market_value: float | None = 10_000_000,
    contract_end: date | None = None,
) -> PlayerInstance:
    player = Player(full_name=f"Player {uid}", normalized_name=f"player {uid}")
    db.add(player)
    db.commit()
    instance = PlayerInstance(player_id=player.id, fm_save_id=save.id, save_local_uid=uid, position="ST", club_id=club.id)
    db.add(instance)
    db.commit()
    snapshot = PlayerSnapshot(
        player_instance_id=instance.id,
        observed_at=datetime(2026, 7, 1, 12, 0),
        market_value=market_value,
        position="ST",
        contract_end=contract_end,
        source="test",
    )
    db.add(snapshot)
    db.commit()
    instance.latest_snapshot_id = snapshot.id
    db.commit()
    return instance


def _transfer(
    db: Session,
    save: FmSave,
    *,
    record: str,
    from_club: Club,
    to_club: Club,
    fee: float = 8_000_000,
    instance: PlayerInstance | None = None,
) -> Transfer:
    row = Transfer(
        fm_save_id=save.id,
        source_record_id=record,
        player_instance_id=instance.id if instance else None,
        player_name=f"Player {record}",
        from_club_id=from_club.id,
        to_club_id=to_club.id,
        from_club_name=from_club.name,
        to_club_name=to_club.name,
        transfer_type="permanent",
        status="completed",
        transfer_date=date(2026, 7, 15),
        season="2026/27",
        currency="EUR",
        base_fee=fee,
        effective_fee=fee,
        player_age_at_transfer=24,
        contract_remaining_months=24,
        source="csv_import",
        confidence=1.0,
        verification_status="VERIFIED",
    )
    db.add(row)
    db.commit()
    return row


def _clause(db: Session, save: FmSave, transfer: Transfer, *, kind: str, amount: float | None) -> TransferClause:
    row = TransferClause(
        fm_save_id=save.id,
        transfer_id=transfer.id,
        clause_type=kind,
        amount=amount,
        currency="EUR",
        source="import",
        verification_status="IMPORTED",
        dedupe_key=f"{transfer.id}-{kind}-{amount}",
    )
    db.add(row)
    db.commit()
    return row


def test_clause_learning_engine_is_gone_and_ledger_learning_writes_no_clause_stats(db: Session, save: FmSave) -> None:
    buyer = _club(db, save, "B1", "Buyer")
    seller = _club(db, save, "S1", "Seller")
    instance = _instance(db, save, club=seller, uid="p1")
    transfer = _transfer(db, save, record="T1", from_club=seller, to_club=buyer, instance=instance)
    _clause(db, save, transfer, kind="INSTALLMENT", amount=3_000_000)
    _clause(db, save, transfer, kind="SELL_ON_PERCENTAGE", amount=None)

    assert not hasattr(clause_learning, "TransferClauseLearningEngine")

    # 旧版本已写入的条款学习历史必须保留，只用于审计，不再更新。
    legacy = ClubTransferProfile(
        fm_save_id=save.id,
        club_id=buyer.id,
        priority="global",
        sample_size=5,
        stats_json=json.dumps({"clause_learning": {"transactions": 5}}),
    )
    db.add(legacy)
    db.commit()

    result = clause_learning.LedgerBehaviorLearningEngine(db, save.id).run()
    assert result["clause_learning"] == "DISABLED"

    profile = db.scalar(
        select(ClubTransferProfile).where(
            ClubTransferProfile.fm_save_id == save.id,
            ClubTransferProfile.club_id == buyer.id,
        )
    )
    assert profile is not None
    stats = json.loads(profile.stats_json)
    assert stats["clause_learning"] == {"transactions": 5}
    assert "clause_types" not in stats["ledger_bidirectional"]["buyer"]
    assert stats["ledger_bidirectional"]["buyer"]["deals"] == 1

    # 原始条款记录必须保留，只读用于审计。
    assert len(list(db.scalars(select(TransferClause)))) == 2


def test_clause_preference_evaluation_no_longer_writes_records(client, db: Session, save: FmSave) -> None:
    assert not hasattr(learning_evaluation, "evaluate_clause_preferences")
    response = client.post("/api/v1/market/learning/evaluate")
    assert response.status_code == 200
    body = response.json()
    assert body["clause_preferences"] is None
    assert body["clause_learning"] == "DISABLED"
    assert "price_model" in body
    rows = list(
        db.scalars(
            select(LearningEvaluation).where(
                LearningEvaluation.fm_save_id == save.id,
                LearningEvaluation.evaluation_type == "clause_preferences",
            )
        )
    )
    assert rows == []


def test_club_profile_and_strategy_have_no_clause_features(db: Session, save: FmSave) -> None:
    buyer = _club(db, save, "B1", "Buyer")
    seller = _club(db, save, "S1", "Seller")
    instance = _instance(db, save, club=seller, uid="p1")
    transfer = _transfer(db, save, record="T1", from_club=seller, to_club=buyer, instance=instance)
    _clause(db, save, transfer, kind="INSTALLMENT", amount=3_000_000)

    club_profiles.rebuild_profiles(db, save.id)
    profile = club_profiles.get_profile(db, save.id, buyer.id)
    buyer_profile = profile["buyer_profile"]
    assert "clause_mix" not in buyer_profile
    assert "installment_tendency" not in buyer_profile
    assert "addon_tendency" not in buyer_profile
    assert "sell_on_tendency" not in buyer_profile

    insights = transfer_strategy.insights(db, save.id)
    keys = {item["key"] for item in insights["patterns"]}
    assert not keys & {"installments", "addons", "loan_buyout", "sell_on"}

    habits = transfer_strategy.club_habits(db, save.id, buyer.id)
    assert "installments" not in habits["observations"]
    assert "addons" not in habits["observations"]
    assert "buyout" not in habits["observations"]
    assert not {item["key"] for item in habits["patterns"]} & {"installment_usage", "addon_usage"}


def test_rule_based_proposals_work_without_historical_clause_samples(db: Session, save: FmSave) -> None:
    buyer = _club(db, save, "B1", "Buyer")
    seller = _club(db, save, "S1", "Seller")
    instance = _instance(db, save, club=seller, uid="p1", market_value=12_000_000)

    result = proposal_optimizer.generate_proposals(db, save.id, instance.id, budget=100_000_000)
    by_type = {row["structure_type"]: row for row in result["proposals"]}
    assert set(by_type) == {
        "PERMANENT",
        "INSTALLMENTS",
        "FEE_PLUS_ADDONS",
        "LOAN_WITH_OPTION",
        "LOAN_WITH_OBLIGATION",
    }
    assert all(row["recommendation_basis"] == "RULE_BASED_TEMPLATE" for row in result["proposals"])
    assert all(row["historical_clause_learning"] == "DISABLED" for row in result["proposals"])
    assert result["plans"]["low_risk"]["structure_type"] == "LOAN_WITH_OPTION"
    assert result["plans"]["balanced"] is not None
    assert result["plans"]["high_competitiveness"] is not None
    for band in ("low_risk", "balanced", "high_competitiveness"):
        detail = result["plans"]["details"][band]
        assert detail["why"]
        assert detail["seller_attractiveness"]
        assert detail["budget_impact"] is not None
        assert "接受概率" in detail["note"]


def test_historical_clause_data_does_not_change_rule_parameters(db: Session, save: FmSave) -> None:
    buyer = _club(db, save, "B1", "Buyer")
    seller = _club(db, save, "S1", "Seller")
    instance = _instance(db, save, club=seller, uid="p1")

    base = proposal_optimizer.generate_proposals(db, save.id, instance.id, budget=100_000_000)
    base_ratio = next(r for r in base["proposals"] if r["structure_type"] == "INSTALLMENTS")["structure_ratios"]
    base_addon = next(r for r in base["proposals"] if r["structure_type"] == "FEE_PLUS_ADDONS")["structure_ratios"]

    transfer = _transfer(db, save, record="T1", from_club=seller, to_club=buyer, instance=instance)
    for index in range(6):
        _clause(db, save, transfer, kind="INSTALLMENT", amount=1_000_000 + index)
        _clause(db, save, transfer, kind="ADDON", amount=500_000 + index)
    transfer.sell_on_clause_pct = 50.0
    db.commit()

    changed = proposal_optimizer.generate_proposals(db, save.id, instance.id, budget=100_000_000)
    changed_ratio = next(r for r in changed["proposals"] if r["structure_type"] == "INSTALLMENTS")["structure_ratios"]
    changed_addon = next(r for r in changed["proposals"] if r["structure_type"] == "FEE_PLUS_ADDONS")["structure_ratios"]
    assert changed_ratio == base_ratio
    assert changed_addon == base_addon
    assert "structure_evidence" not in changed


def test_budget_and_value_change_rule_proposals(db: Session, save: FmSave) -> None:
    buyer = _club(db, save, "B1", "Buyer")
    seller = _club(db, save, "S1", "Seller")
    cheap = _instance(db, save, club=seller, uid="p1", market_value=10_000_000)
    rich = _instance(db, save, club=seller, uid="p2", market_value=40_000_000)

    low_budget = proposal_optimizer.generate_proposals(db, save.id, cheap.id, budget=1_000)
    high_budget = proposal_optimizer.generate_proposals(db, save.id, cheap.id, budget=100_000_000)
    low_share = next(
        r for r in low_budget["proposals"] if r["structure_type"] == "INSTALLMENTS"
    )["structure_ratios"]["installments_share"]
    high_share = next(
        r for r in high_budget["proposals"] if r["structure_type"] == "INSTALLMENTS"
    )["structure_ratios"]["installments_share"]
    assert low_share > high_share

    rich_result = proposal_optimizer.generate_proposals(db, save.id, rich.id, budget=100_000_000)
    rich_fee = next(r for r in rich_result["proposals"] if r["structure_type"] == "PERMANENT")["fixed_fee"]
    cheap_fee = next(r for r in high_budget["proposals"] if r["structure_type"] == "PERMANENT")["fixed_fee"]
    assert rich_fee > cheap_fee


def test_unknown_value_produces_no_fake_quote(db: Session, save: FmSave) -> None:
    seller = _club(db, save, "S1", "Seller")
    instance = _instance(db, save, club=seller, uid="p1", market_value=None)
    result = proposal_optimizer.generate_proposals(db, save.id, instance.id, budget=50_000_000)
    assert result["proposals"] == []
    assert result["plans"]["low_risk"] is None


def test_currency_mismatch_preserves_amounts_and_flags_unknown(db: Session, save: FmSave) -> None:
    seller = _club(db, save, "S1", "Seller")
    instance = _instance(db, save, club=seller, uid="p1", market_value=15_000_000)
    result = proposal_optimizer.generate_proposals(
        db, save.id, instance.id, budget=20_000_000, currency="GBP"
    )
    permanent = next(r for r in result["proposals"] if r["structure_type"] == "PERMANENT")
    assert permanent["fixed_fee"] == 15_000_000
    assert permanent["currency"] == "EUR"
    assert permanent["affordability"]["status"] == "UNKNOWN_CURRENCY"


def test_certain_and_potential_spend_are_separated(db: Session, save: FmSave) -> None:
    seller = _club(db, save, "S1", "Seller")
    instance = _instance(db, save, club=seller, uid="p1", market_value=20_000_000)
    result = proposal_optimizer.generate_proposals(db, save.id, instance.id, budget=100_000_000)
    by_type = {row["structure_type"]: row for row in result["proposals"]}
    addons = by_type["FEE_PLUS_ADDONS"]
    assert addons["certain_future_spend"] == 0.0
    assert addons["conditional_amount"] is not None
    option = by_type["LOAN_WITH_OPTION"]
    assert option["certain_future_spend"] == 0.0
    assert option["potential_future_spend"] == option["buyout_amount"]
    obligation = by_type["LOAN_WITH_OBLIGATION"]
    assert obligation["potential_future_spend"] == 0.0
    assert obligation["certain_future_spend"] == obligation["buyout_amount"]


def test_negotiation_goal_adjusts_payment_structure(db: Session, save: FmSave) -> None:
    seller = _club(db, save, "S1", "Seller")
    instance = _instance(db, save, club=seller, uid="p1", market_value=20_000_000)
    balanced = proposal_optimizer.generate_proposals(
        db, save.id, instance.id, budget=100_000_000, negotiation_goal="balanced"
    )
    minimize = proposal_optimizer.generate_proposals(
        db, save.id, instance.id, budget=100_000_000, negotiation_goal="minimize_upfront"
    )
    accept = proposal_optimizer.generate_proposals(
        db, save.id, instance.id, budget=100_000_000, negotiation_goal="maximize_acceptance"
    )

    def share(result, structure: str) -> float:
        return next(r for r in result["proposals"] if r["structure_type"] == structure)["structure_ratios"][
            "installments_share"
        ]

    assert share(minimize, "INSTALLMENTS") > share(balanced, "INSTALLMENTS")
    assert share(accept, "INSTALLMENTS") < share(balanced, "INSTALLMENTS")


def test_feedback_only_records_confirmed_completed_amount(db: Session, save: FmSave) -> None:
    seller = _club(db, save, "S1", "Seller")
    instance = _instance(db, save, club=seller, uid="p1")
    pending = proposal_optimizer.record_decision_feedback(
        db,
        save.id,
        instance_id=instance.id,
        structure_type="INSTALLMENTS",
        adopted=True,
        outcome="negotiating",
        actual_fee=9_000_000,
        actual_terms={"installments": 3},
    )
    assert pending["outcome_amount"] is None
    confirmed = proposal_optimizer.record_decision_feedback(
        db,
        save.id,
        instance_id=instance.id,
        structure_type="INSTALLMENTS",
        adopted=True,
        outcome="completed",
        actual_fee=9_000_000,
    )
    assert confirmed["outcome_amount"] == 9_000_000
