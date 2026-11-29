"""V4.3 Phase 3：跨赛季市场知识的回退链、真实性与隔离。"""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from app.agent_runtime import AgentRuntime
from app.agent_runtime.model_provider import RuleProvider
from app.agent_runtime.state import Limits
from app.models import FmSave, Player, PlayerInstance, Transfer, User
from app.services.market_knowledge import MIN_SAMPLE, market_baseline
from tests.conftest import SessionFactory
from tests.helpers import club_row, import_document, player_row, scan_document


def _limits() -> Limits:
    return Limits(
        max_steps=8,
        max_tool_calls=5,
        task_timeout_seconds=60,
        model_timeout_seconds=5,
        tool_timeout_seconds=5,
        max_concurrent_tasks=1,
        event_buffer=50,
        approval_ttl_seconds=60,
        max_tool_retries=2,
        max_evidence_attempts=1,
    )


def _runtime() -> AgentRuntime:
    from langgraph.checkpoint.memory import InMemorySaver

    return AgentRuntime(
        session_factory=SessionFactory,
        provider=RuleProvider(),
        checkpointer=InMemorySaver(),
        limits=_limits(),
    )


def _seed_players(db, save: FmSave) -> None:
    document = scan_document(
        scan_id=f"v43-mk-{save.id}",
        clubs=[club_row("C1", "Northbridge United", user_club=True), club_row("C2", "Kingsport City")],
        players=[player_row("P1", "Zhang Wei", ca=150, pa=170, position="ST", age=22)],
    )
    import_document(db, document)
    db.commit()


def _second_save(db, save: FmSave) -> FmSave:
    user = db.scalar(select(User))
    record = FmSave(user_id=user.id, name="第二存档", game_version="27.0", game_build="test", is_active=False)
    db.add(record)
    db.commit()
    return record


def _instance(db, save: FmSave, uid: str = "PI1") -> PlayerInstance:
    player = db.scalar(select(Player).limit(1))
    instance = PlayerInstance(player_id=player.id, fm_save_id=save.id, save_local_uid=uid, position="ST")
    db.add(instance)
    db.commit()
    return instance


def _transfer(
    db,
    save: FmSave,
    instance: PlayerInstance,
    *,
    fee: float | None,
    season: str,
    status: str = "completed",
    transfer_type: str = "permanent",
    currency: str = "EUR",
    age: int = 22,
    record: str,
    source: str = "test",
) -> Transfer:
    row = Transfer(
        fm_save_id=save.id,
        source_record_id=record,
        player_instance_id=instance.id,
        player_name="Zhang Wei",
        transfer_date=date(2026, 7, 1),
        season=season,
        transfer_type=transfer_type,
        status=status,
        currency=currency,
        base_fee=fee,
        fee_paid=fee if status == "completed" else None,
        effective_fee=fee if status == "completed" else None,
        player_age_at_transfer=age,
        player_ca_at_transfer=150,
        source=source,
    )
    db.add(row)
    db.commit()
    return row


def test_completed_and_priced_only(db, save: FmSave) -> None:
    _seed_players(db, save)
    instance = _instance(db, save)
    for index, fee in enumerate([10_000_000, 20_000_000, 30_000_000]):
        _transfer(db, save, instance, fee=fee, season="2026/27", record=f"T{index}")
    _transfer(db, save, instance, fee=99_000_000, season="2026/27", status="pending", record="TP")
    _transfer(db, save, instance, fee=None, season="2026/27", record="TN")
    _transfer(db, save, instance, fee=77_000_000, season="2026/27", transfer_type="loan", record="TL")

    market = market_baseline(db, save.id, {"season": "2026/27", "position_group": "FW"})

    assert market["sample_size"] == 3
    assert market["median"] == 20_000_000
    assert market["p25"] == 15_000_000  # 线性插值：(10m, 20m) 的 25% 位置
    assert market["total_completed"] == 4  # 含一条金额 NULL 的已完成交易
    assert market["fee_coverage"] == pytest.approx(0.75)
    assert any("未披露金额" in warning for warning in market["warnings"])
    assert market["not_a_quote"] is True
    assert market["is_quote"] is False


def test_season_fallback_prefers_same_save_history(db, save: FmSave) -> None:
    _seed_players(db, save)
    instance = _instance(db, save)
    for index in range(MIN_SAMPLE):
        _transfer(db, save, instance, fee=20_000_000 + index, season="2024/25", record=f"H{index}")
    for index in range(2):
        _transfer(db, save, instance, fee=30_000_000 + index, season="2026/27", record=f"B{index}")

    market = market_baseline(db, save.id, {"season": "2026/27", "position_group": "FW"})

    assert market["baseline_source"] == "same_save_history"
    assert market["sample_size"] == MIN_SAMPLE + 2
    assert market["fallback_chain"][0]["source"] == "current_season"
    assert market["fallback_chain"][0]["sample_size"] == 2
    assert any("回退" in warning for warning in market["warnings"])


def test_cross_save_fallback_marks_confidence_medium(db, save: FmSave) -> None:
    _seed_players(db, save)
    instance = _instance(db, save)
    for index in range(MIN_SAMPLE + 2):
        _transfer(db, save, instance, fee=25_000_000 + index, season="2025/26", record=f"X{index}")
    other = _second_save(db, save)

    market = market_baseline(db, other.id, {})

    assert market["baseline_source"] == "cross_save"
    assert market["sample_size"] == MIN_SAMPLE + 2
    assert market["confidence"] == "medium"
    assert any("跨存档历史" in warning for warning in market["warnings"])


def test_cross_save_fallback_excludes_synthetic_fixture(db, save: FmSave) -> None:
    """合成演示数据不得通过跨存档回退进入真实存档的市场知识。"""
    _seed_players(db, save)
    instance = _instance(db, save)
    for index in range(MIN_SAMPLE + 2):
        _transfer(
            db, save, instance, fee=25_000_000 + index, season="2025/26",
            record=f"SYN{index}", source="synthetic_fixture",
        )
    other = _second_save(db, save)

    market = market_baseline(db, other.id, {"position_group": "FW"})

    assert market["sample_size"] == 0
    assert market["total_completed"] == 0
    assert market["confidence"] == "none"
    assert market["baseline_source"] == "cross_save"
    assert any("样本不足" in warning for warning in market["warnings"])


def test_insufficient_sample_is_low_confidence_and_explicit(db, save: FmSave) -> None:
    _seed_players(db, save)
    instance = _instance(db, save)
    _transfer(db, save, instance, fee=15_000_000, season="2026/27", record="S1")

    market = market_baseline(db, save.id, {"season": "2026/27", "position_group": "FW", "age_band": "u21"})

    assert market["sample_sufficient"] is False
    assert market["confidence"] == "low"
    assert any("不能当作真实报价" in warning for warning in market["warnings"])


def test_runtime_price_task_adds_market_baseline_reference(client, db, save: FmSave) -> None:
    _seed_players(db, save)
    instance = _instance(db, save)
    for index in range(MIN_SAMPLE):
        _transfer(db, save, instance, fee=20_000_000 + index, season="2026/27", record=f"R{index}")

    runtime = _runtime()
    user = db.scalar(select(User))
    task = runtime.create_task(db, user=user, save=save, goal="前锋的成交价格中位数是多少？", task_type="general")
    result = runtime.run(task.id)

    assert result["execution_status"] == "completed", result.get("error")
    tools = {item.get("plan_tool") for item in result["tool_results"]}
    assert {"transfer_price_stats", "market_baseline"} <= tools
    baseline = next(item for item in result["tool_results"] if item.get("plan_tool") == "market_baseline")
    assert baseline["result"]["not_a_quote"] is True
    assert baseline["result"]["sample_size"] >= MIN_SAMPLE
