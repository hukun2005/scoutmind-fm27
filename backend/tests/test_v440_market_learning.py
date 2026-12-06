"""V4.4.0–V4.4.4：窗口、条款、画像、预算、方案与存档隔离。"""

from __future__ import annotations

import json
from datetime import date

import pytest
from sqlalchemy import select

from app.agents import tools
from app.agents.llm_planner import TOOL_SPECS
from app.models import (
    Club,
    ClubTransferProfile,
    DecisionRecord,
    FmSave,
    Player,
    PlayerInstance,
    Transfer,
    TransferClause,
    TransferWindow,
    User,
)
from app.services import (
    budget_affordability,
    club_profiles,
    learning_evaluation,
    market_initialization,
    proposal_optimizer,
    transfer_clauses,
    transfer_windows,
)


def _club(db, save: FmSave, uid: str, name: str) -> Club:
    club = Club(fm_save_id=save.id, uid=uid, name=name, league="Test League", nation="Testland")
    db.add(club)
    db.commit()
    return club


def _instance(db, save: FmSave, uid: str = "PI1", position: str = "ST") -> PlayerInstance:
    player = Player(full_name=uid, normalized_name=uid.lower())
    db.add(player)
    db.commit()
    instance = PlayerInstance(
        player_id=player.id, fm_save_id=save.id, save_local_uid=uid, position=position
    )
    db.add(instance)
    db.commit()
    return instance


def _transfer(
    db,
    save: FmSave,
    *,
    record: str,
    from_club: Club,
    to_club: Club,
    transfer_date: date = date(2026, 7, 15),
    fee: float | None = 10_000_000,
    transfer_type: str = "permanent",
    status: str = "completed",
    sell_on_pct: float | None = None,
    loan_fee: float | None = None,
    wage: float | None = None,
    instance: PlayerInstance | None = None,
) -> Transfer:
    row = Transfer(
        fm_save_id=save.id,
        source_record_id=record,
        player_name=f"Player {record}",
        player_instance_id=instance.id if instance else None,
        from_club_id=from_club.id,
        to_club_id=to_club.id,
        from_club_name=from_club.name,
        to_club_name=to_club.name,
        transfer_type=transfer_type,
        status=status,
        transfer_date=transfer_date,
        season=transfer_windows.season_for_date(transfer_date),
        currency="EUR",
        base_fee=fee,
        effective_fee=fee,
        sell_on_clause_pct=sell_on_pct,
        loan_fee=loan_fee,
        wage_contribution=wage,
        player_age_at_transfer=24,
        source="import",
        confidence=0.9,
        verification_status="VERIFIED",
    )
    db.add(row)
    db.commit()
    return row


def test_season_and_recent_windows() -> None:
    assert transfer_windows.season_for_date(date(2026, 8, 1)) == "2026/27"
    assert transfer_windows.season_for_date(date(2026, 2, 1)) == "2025/26"
    specs = transfer_windows.derive_recent_windows(date(2026, 10, 1), country="England")
    assert {spec.window_type for spec in specs} == {"SUMMER", "WINTER"}
    assert all(spec.start_date is not None for spec in specs)
    # 未识别国家/联赛不得用全球参考日期冒充该存档窗口。
    unknown = transfer_windows.derive_recent_windows(date(2026, 10, 1))
    assert all(spec.start_date is None for spec in unknown)
    assert all(spec.status == transfer_windows.WINDOW_DATE_UNKNOWN for spec in unknown)


def test_windows_have_no_dates_without_trusted_game_date(db, save) -> None:
    windows = transfer_windows.ensure_windows(db, save.id, None)
    assert len(windows) == 2
    for window in windows:
        assert window.start_date is None
        assert window.coverage_status == "UNKNOWN"
        assert window.source == transfer_windows.SOURCE_UNKNOWN


def test_clause_sync_is_idempotent(db, save) -> None:
    home = _club(db, save, "C1", "Home")
    away = _club(db, save, "C2", "Away")
    _transfer(db, save, record="T1", from_club=away, to_club=home, sell_on_pct=10.0, wage=5000)
    first = transfer_clauses.sync_from_components(db, save.id)
    second = transfer_clauses.sync_from_components(db, save.id)
    assert first["created"] > 0
    assert second["created"] == 0
    types = {row.clause_type for row in db.scalars(select(TransferClause))}
    assert {"FIXED_FEE", "SELL_ON_PERCENTAGE", "WAGE_CONTRIBUTION"} <= types
    # 二转分成是百分比，不是金额。
    clause = db.scalar(select(TransferClause).where(TransferClause.clause_type == "SELL_ON_PERCENTAGE"))
    assert clause.amount is None and clause.percentage == 10.0


def test_club_profile_separates_buyer_seller_and_loans(db, save) -> None:
    home = _club(db, save, "C1", "Home")
    away = _club(db, save, "C2", "Away")
    buyer = _club(db, save, "C3", "Buyer")
    _transfer(db, save, record="T1", from_club=away, to_club=home, instance=_instance(db, save, "P1"))
    _transfer(db, save, record="T2", from_club=away, to_club=buyer, fee=20_000_000)
    _transfer(
        db, save, record="T3", from_club=buyer, to_club=home, transfer_type="loan", fee=None, loan_fee=1_000_000
    )
    result = club_profiles.rebuild_profiles(db, save.id)
    assert result["clubs"] >= 2
    profile = club_profiles.get_profile(db, save.id, buyer.id)
    assert profile["sample_size"] == 2
    assert profile["buyer_profile"]["deals"] == 1  # 只统计永久转会
    assert profile["loan_seller_profile"]["loan_count"] == 1
    assert profile["seller_profile"]["deals"] == 0


def test_budget_buckets_and_unknown_currency(db, save) -> None:
    snapshot = budget_affordability.record_budget_snapshot(
        db, save.id, total_budget=10_000_000, currency="EUR", wage_budget=2_000_000
    )
    ok = budget_affordability.assess_affordability(
        db, save.id, fixed_fee=8_000_000, currency="EUR", upfront_fee=4_000_000,
        installments_total=4_000_000, conditional_amount=2_000_000, wage_cost=500_000,
        snapshot=snapshot,
    )
    assert ok["status"] == "AFFORDABLE"
    # 条件性奖金不算确定支出。
    assert ok["committed_total"] == 8_000_000
    over = budget_affordability.assess_affordability(
        db, save.id, fixed_fee=15_000_000, currency="EUR", upfront_fee=15_000_000,
        wage_cost=500_000, snapshot=snapshot,
    )
    assert over["status"] == "TRANSFER_FEE_UNAFFORDABLE"
    # 工资预算独立判断：转会费可负担但工资超预算。
    wage = budget_affordability.assess_affordability(
        db, save.id, fixed_fee=1_000_000, currency="EUR", wage_cost=3_000_000, snapshot=snapshot
    )
    assert wage["status"] == "WAGE_UNAFFORDABLE"
    both = budget_affordability.assess_affordability(
        db, save.id, fixed_fee=15_000_000, currency="EUR", wage_cost=3_000_000, snapshot=snapshot
    )
    assert both["status"] == "BOTH_UNAFFORDABLE"
    # 缺少工资证据时不能返回完全 AFFORDABLE。
    no_wage = budget_affordability.assess_affordability(
        db, save.id, fixed_fee=1_000_000, currency="EUR", snapshot=snapshot
    )
    assert no_wage["status"] == "CONDITIONAL"
    mismatch = budget_affordability.assess_affordability(
        db, save.id, fixed_fee=1_000_000, currency="GBP", snapshot=snapshot
    )
    assert mismatch["status"] == "UNKNOWN_CURRENCY"


def test_no_budget_is_unknown_not_zero(db, save) -> None:
    result = budget_affordability.assess_affordability(db, save.id, fixed_fee=5_000_000, currency="EUR")
    assert result["status"] == "UNKNOWN_BUDGET"
    assert result["budget"] is None


def test_proposals_need_price_evidence_and_feedback_is_recorded(db, save) -> None:
    home = _club(db, save, "C1", "Home")
    away = _club(db, save, "C2", "Away")
    instance = _instance(db, save, "P1")
    result = proposal_optimizer.generate_proposals(db, save.id, instance.id, budget=20_000_000)
    assert result["proposals"] == []  # 没有身价/成交样本时不编造金额
    feedback = proposal_optimizer.record_decision_feedback(
        db, save.id, instance_id=instance.id, structure_type="PERMANENT", adopted=True
    )
    record = db.get(DecisionRecord, feedback["decision_id"])
    assert record is not None and record.status == "adopted"
    assert record.outcome is None and record.outcome_amount is None


def test_market_initialization_reports_blocked_sources(db, save) -> None:
    report = market_initialization.initialize_market(db, save.id)
    assert report["status"] in {"PARTIAL", "BLOCKED", "BLOCKED_BY_SOURCE"}
    assert report["initialization"]["save_id"] == save.id
    assert report["global_complete"] is False
    statuses = {item["key"]: item["status"] for item in report["sources"]}
    assert statuses["deal_table"] == "BLOCKED"
    assert statuses["csv_json_import"] == "AVAILABLE"
    assert db.scalar(select(TransferWindow)) is not None


def test_save_isolation(db, save) -> None:
    user = db.scalar(select(User))
    other = FmSave(user_id=user.id, name="另一个存档", is_active=False)
    db.add(other)
    db.commit()
    home = _club(db, save, "C1", "Home")
    away = _club(db, save, "C2", "Away")
    _transfer(db, save, record="T1", from_club=away, to_club=home)
    learn_a = learning_evaluation.learning_quality(db, save.id)
    learn_b = learning_evaluation.learning_quality(db, other.id)
    assert learn_a["transfers"]["discovered"] == 1
    assert learn_b["transfers"]["discovered"] == 0


def test_api_status_initialize_and_budget(client, save) -> None:
    status = client.get("/api/v1/market/learning/status")
    assert status.status_code == 200
    body = status.json()
    assert body["global_complete"] is False
    assert body["save_id"] == save.id

    initialized = client.post("/api/v1/market/learning/initialize", json={"resume": False})
    assert initialized.status_code == 200
    assert initialized.json()["global_complete"] is False

    recommended = client.post(
        "/api/v1/recruitment/budget-aware",
        json={"budget": 5_000_000, "currency": "EUR", "limit": 5},
    )
    assert recommended.status_code == 200
    assert recommended.json()["budget_status"] == "PROVIDED"


def test_transfer_state_machine_rejects_agreed_to_completed_shortcut(db, save) -> None:
    from app.services import transfer_event_state as sm

    with pytest.raises(sm.InvalidTransition):
        sm.validate_transition(sm.OBSERVED, sm.VERIFIED_COMPLETED)
    sm.validate_transition(sm.OBSERVED, sm.CANDIDATE)
    sm.validate_transition(sm.CANDIDATE, sm.AGREED)
    sm.validate_transition(sm.AGREED, sm.VERIFIED_COMPLETED)
    event = sm.record_transition(
        db,
        save.id,
        player_instance_id=None,
        player_identity="Player X",
        event_type="transfer_completed",
        current_state=sm.AGREED,
        target_state=sm.VERIFIED_COMPLETED,
        amount=12_000_000,
        currency="EUR",
        source="import",
    )
    assert event.learning_eligible is True
    again = sm.record_transition(
        db,
        save.id,
        player_instance_id=None,
        player_identity="Player X",
        event_type="transfer_completed",
        current_state=sm.AGREED,
        target_state=sm.VERIFIED_COMPLETED,
        amount=12_000_000,
        currency="EUR",
        source="import",
    )
    assert again.id == event.id


def test_new_tools_are_registered() -> None:
    for name in (
        "get_global_transfer_market",
        "get_transfer_window_history",
        "get_transfer_clause_history",
        "get_player_transfer_affordability",
        "get_budget_aware_recommendations",
        "compare_transfer_structures",
        "get_transfer_learning_evidence",
        "get_learning_quality",
    ):
        assert name in tools.TOOL_NAMES
    assert {"global_transfer_market", "budget_aware_recommendations", "learning_quality"} <= set(TOOL_SPECS)
