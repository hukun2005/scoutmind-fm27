"""V4.4.6 P0：覆盖口径、扫描状态机、窗口策略、工资预算、证据驱动方案与调度中心。"""

from __future__ import annotations

from datetime import date, datetime

import pytest
from sqlalchemy import select

from app.models import (
    BackgroundTask,
    Club,
    FmSave,
    Player,
    PlayerInstance,
    PlayerSnapshot,
    Transfer,
    TransferLearningSession,
    TransferSource,
)
from app.services import (
    budget_affordability,
    collection_scheduler,
    market_coverage,
    market_initialization,
    proposal_optimizer,
    transfer_clauses,
    transfer_windows,
)
from app.utils import utcnow


def _club(db, save: FmSave, uid: str, name: str, nation: str = "England", league: str = "Premier League"):
    club = Club(fm_save_id=save.id, uid=uid, name=name, league=league, nation=nation)
    db.add(club)
    db.commit()
    return club


def _source(db, name: str, kind: str) -> TransferSource:
    source = TransferSource(name=name, kind=kind, license="test", supports_history=True)
    db.add(source)
    db.commit()
    return source


def _transfer(
    db,
    save: FmSave,
    *,
    record: str,
    source_id: int | None = None,
    source_name: str = "manual",
    status: str = "completed",
    confidence: float | None = 0.9,
    verification_status: str = "VERIFIED",
    fee: float | None = 10_000_000,
    transfer_type: str = "permanent",
    transfer_date: date = date(2026, 7, 15),
    currency: str = "EUR",
    loan_fee: float | None = None,
    wage: float | None = None,
    addons: float | None = None,
    sell_on: float | None = None,
    from_club_id: int | None = None,
    to_club_id: int | None = None,
) -> Transfer:
    row = Transfer(
        fm_save_id=save.id,
        source_record_id=record,
        player_name=f"Player {record}",
        from_club_id=from_club_id,
        to_club_id=to_club_id,
        from_club_name="Home" if from_club_id else None,
        to_club_name="Away" if to_club_id else None,
        transfer_type=transfer_type,
        status=status,
        transfer_date=transfer_date,
        season=transfer_windows.season_for_date(transfer_date),
        currency=currency,
        base_fee=fee,
        effective_fee=fee,
        loan_fee=loan_fee,
        wage_contribution=wage,
        addons_potential=addons,
        sell_on_clause_pct=sell_on,
        source=source_name,
        source_id=source_id,
        confidence=confidence,
        verification_status=verification_status,
    )
    db.add(row)
    db.commit()
    return row


def test_breakdown_separates_import_from_auto_coverage(db, save) -> None:
    home = _club(db, save, "C1", "Home")
    away = _club(db, save, "C2", "Away")
    imported = _source(db, "transfers.csv", "csv")
    auto = _source(db, "live-reader", "reader")
    synthetic = _source(db, "synthetic_fixture", "synthetic")

    _transfer(db, save, record="I1", source_id=imported.id, source_name="transfers.csv", from_club_id=away.id, to_club_id=home.id)
    _transfer(db, save, record="A1", source_id=auto.id, source_name="live-reader", from_club_id=away.id, to_club_id=home.id)
    _transfer(db, save, record="A2", source_id=auto.id, source_name="live-reader", confidence=0.3, from_club_id=away.id, to_club_id=home.id)
    _transfer(db, save, record="S1", source_id=synthetic.id, source_name="synthetic_fixture", from_club_id=away.id, to_club_id=home.id)
    _transfer(db, save, record="P1", status="agreed", from_club_id=away.id, to_club_id=home.id)
    _transfer(db, save, record="N1", currency="", from_club_id=away.id, to_club_id=home.id)

    stats = market_coverage.breakdown(db, save.id)
    assert stats.discovered == 6
    # 导入（含无来源登记的手工行）只算 IMPORTED，不提升自动采集覆盖。
    assert stats.imported == 3
    assert stats.auto_captured == 2  # 一条 verified + 一条低置信度（待复核）
    assert stats.auto_verified == 1
    assert stats.review_required == 2  # 低置信度 + 缺币种
    assert stats.unsupported == 1
    assert stats.captured == 5  # verified 2 + review 2 + agreed 1


def test_scan_state_machine_rejects_data_equals_completed() -> None:
    assert market_coverage.validate_scan_transition("NOT_STARTED", "QUEUED") == "QUEUED"
    with pytest.raises(market_coverage.InvalidScanTransition):
        market_coverage.validate_scan_transition("QUEUED", "PARTIAL")
    stats = market_coverage.CoverageBreakdown(discovered=1, captured=1, verified=1)
    state, reason = market_coverage.derive_scan_state(stats)
    assert state == market_coverage.SCAN_PARTIAL
    assert "导入" in reason
    blocked, _ = market_coverage.derive_scan_state(market_coverage.CoverageBreakdown())
    assert blocked == market_coverage.SCAN_BLOCKED


def test_market_initialization_never_marks_completed(db, save) -> None:
    _club(db, save, "C1", "Home")
    _transfer(db, save, record="T1")
    report = market_initialization.initialize_market(db, save.id)
    statuses = {window.scan_status for window in db.scalars(select(transfer_windows.TransferWindow))}
    assert "COMPLETED" not in statuses
    assert statuses <= {"PARTIAL", "BLOCKED"}
    assert report["global_complete"] is False
    assert report["evidence"]["imported"] == 1
    assert report["evidence"]["auto_captured"] == 0


def test_windows_follow_country_policy_and_window_status() -> None:
    england = transfer_windows.derive_recent_windows(date(2026, 10, 1), country="England")
    summer = next(spec for spec in england if spec.window_type == "SUMMER")
    winter = next(spec for spec in england if spec.window_type == "WINTER")
    assert summer.start_date == date(2026, 6, 14)
    assert summer.status == transfer_windows.WINDOW_HISTORICAL
    # 最近一个已结束的冬窗是 2026 年初，而不是尚未开始的 2027 年冬窗。
    assert winter.start_date == date(2026, 1, 1)
    assert winter.status == transfer_windows.WINDOW_HISTORICAL
    assert summer.policy_key == "ENG"

    january = transfer_windows.derive_recent_windows(date(2026, 1, 15), country="England")
    open_winter = next(spec for spec in january if spec.window_type == "WINTER")
    assert open_winter.status == transfer_windows.WINDOW_OPEN

    china = transfer_windows.derive_recent_windows(date(2026, 7, 1), country="China")
    cn_summer = next(spec for spec in china if spec.window_type == "SUMMER")
    assert cn_summer.start_date == date(2026, 6, 20)
    assert cn_summer.policy_key == "CHN"

    unknown = transfer_windows.derive_recent_windows(None)
    assert all(spec.status == transfer_windows.WINDOW_DATE_UNKNOWN for spec in unknown)


def test_budget_requires_wage_evidence(db, save) -> None:
    snapshot = budget_affordability.record_budget_snapshot(
        db, save.id, total_budget=20_000_000, wage_budget=1_000_000, committed_wage=400_000
    )
    affordable = budget_affordability.assess_affordability(
        db, save.id, fixed_fee=2_000_000, currency="EUR", wage_cost=300_000, snapshot=snapshot
    )
    assert affordable["status"] == "AFFORDABLE"
    wage_over = budget_affordability.assess_affordability(
        db, save.id, fixed_fee=2_000_000, currency="EUR", wage_cost=900_000, snapshot=snapshot
    )
    assert wage_over["status"] == "WAGE_UNAFFORDABLE"
    assert wage_over["wage_budget"]["remaining"] < 0
    missing = budget_affordability.assess_affordability(
        db, save.id, fixed_fee=None, currency="EUR", snapshot=snapshot
    )
    assert missing["status"] == "INSUFFICIENT_EVIDENCE"


def _instance_with_value(db, save: FmSave, club: Club) -> PlayerInstance:
    player = Player(full_name="Target Player", normalized_name="target player")
    db.add(player)
    db.commit()
    instance = PlayerInstance(
        player_id=player.id, fm_save_id=save.id, save_local_uid="TP1", position="ST", club_id=club.id
    )
    db.add(instance)
    db.commit()
    snapshot = PlayerSnapshot(
        player_instance_id=instance.id,
        observed_at=datetime(2026, 7, 1, 12, 0),
        market_value=15_000_000,
        position="ST",
        source="test",
    )
    db.add(snapshot)
    db.commit()
    instance.latest_snapshot_id = snapshot.id
    db.commit()
    return instance


def test_proposals_are_rule_based_and_ignore_historical_clauses(db, save) -> None:
    """V6.6：历史条款比例不再影响方案参数；五种结构与三档方案仍然生成。"""
    buyer = _club(db, save, "B1", "Buyer")
    seller = _club(db, save, "S1", "Seller")
    instance = _instance_with_value(db, save, seller)
    rows = []
    for index in range(10):
        rows.append(
            _transfer(
                db,
                save,
                record=f"H{index}",
                fee=10_000_000,
                addons=1_000_000 if index < 4 else None,
                sell_on=10.0 if index < 2 else None,
            )
        )
    for row in rows[:6]:
        transfer_clauses.upsert_clause(
            db, save.id, transfer_id=row.id, clause_type="INSTALLMENT", amount=5_000_000, currency="EUR"
        )
    db.commit()

    first = proposal_optimizer.generate_proposals(db, save.id, instance.id, budget=20_000_000)
    first_by_type = {row["structure_type"]: row for row in first["proposals"]}
    assert set(first_by_type) == {
        "PERMANENT", "INSTALLMENTS", "FEE_PLUS_ADDONS", "LOAN_WITH_OPTION", "LOAN_WITH_OBLIGATION",
    }
    assert first["recommendation_basis"] == "RULE_BASED_TEMPLATE"
    assert first["historical_clause_learning"] == "DISABLED"
    assert first["confidence_source"] == "RULE_BASED"
    assert "structure_evidence" not in first
    assert first_by_type["INSTALLMENTS"]["structure_ratios"]["installments_share"] == pytest.approx(0.5)
    assert first_by_type["FEE_PLUS_ADDONS"]["structure_ratios"]["addon_share"] == pytest.approx(0.15)
    assert first_by_type["INSTALLMENTS"]["installment_schedule"]["count"] == 3
    assert first_by_type["INSTALLMENTS"]["certain_future_spend"] > 0
    assert first_by_type["FEE_PLUS_ADDONS"]["certain_future_spend"] == 0.0
    assert first_by_type["LOAN_WITH_OPTION"]["potential_amount"] is not None
    assert first_by_type["LOAN_WITH_OBLIGATION"]["certain_future_spend"] is not None

    # 历史条款数据变化（新增分期、提高二转分成）不得改变规则模板参数。
    for row in rows[6:]:
        transfer_clauses.upsert_clause(
            db, save.id, transfer_id=row.id, clause_type="INSTALLMENT", amount=9_000_000, currency="EUR"
        )
        row.sell_on_clause_pct = 50.0
    db.commit()
    second = proposal_optimizer.generate_proposals(db, save.id, instance.id, budget=20_000_000)
    second_by_type = {row["structure_type"]: row for row in second["proposals"]}
    assert second_by_type["INSTALLMENTS"]["structure_ratios"]["installments_share"] == pytest.approx(
        first_by_type["INSTALLMENTS"]["structure_ratios"]["installments_share"]
    )
    assert second_by_type["FEE_PLUS_ADDONS"]["structure_ratios"]["addon_share"] == pytest.approx(
        first_by_type["FEE_PLUS_ADDONS"]["structure_ratios"]["addon_share"]
    )
    assert second_by_type["PERMANENT"]["sell_on_percentage"] == pytest.approx(10.0)
    assert second["plans"]["low_risk"]["structure_type"] == "LOAN_WITH_OPTION"
    assert second["plans"]["details"]["low_risk"]["seller_attractiveness"]
    assert second["plans"]["details"]["low_risk"]["note"].startswith("卖方吸引力为定性判断")


def test_scheduler_queues_once_and_detects_new_transfers(db, save) -> None:
    _club(db, save, "C1", "Home")
    plan = collection_scheduler.plan(db, save.id)
    assert plan[0]["actions"] == ["MARKET_INIT"]

    first = collection_scheduler.tick(db, save_id=save.id, autostart=False)
    assert len(first["created"]) == 1
    assert first["created"][0]["task_type"] == "MARKET_INIT"
    second = collection_scheduler.tick(db, save_id=save.id, autostart=False)
    assert second["created"] == [] and len(second["reused"]) == 1
    assert db.scalar(select(BackgroundTask)) is not None

    task = db.scalar(select(BackgroundTask))
    task.status = "COMPLETED"
    db.commit()
    learning = TransferLearningSession(fm_save_id=save.id, last_learning_at=utcnow())
    db.add(learning)
    db.commit()
    _transfer(db, save, record="NEW1")
    plan = collection_scheduler.plan(db, save.id)
    assert plan[0]["actions"] == ["TRANSFER_LEARNING"]


def test_scheduler_api_reports_plan(client, save) -> None:
    response = client.get("/api/v1/collection/scheduler/status")
    assert response.status_code == 200
    body = response.json()
    assert body["scheduler"]["enabled"] is False
    assert body["plan"][0]["actions"] == ["MARKET_INIT"]
    assert any(policy["key"] == "ENG" for policy in body["windows"])
