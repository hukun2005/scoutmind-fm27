"""V4.5.3 被动同步 + 全球交易事件测试。

真实数据与 SIMULATED 数据走同一套状态机；本文件中的观测**全部是 SIMULATED**，
只用于验证去重、状态机、证据分级与存档隔离，不代表真实 FM27 采集结果。
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Club,
    FmSave,
    GlobalTransferEvent,
    GlobalTransferEventTransition,
    GlobalTransferEvidence,
    Player,
    PlayerInstance,
    Transfer,
    TransferLearningEvent,
)
from app.services.passive_transfer import (
    BackgroundSyncConfig,
    BackgroundTransferIntelligenceEngine,
    GlobalTransferEventCaptureEngine,
)
from app.services.passive_transfer.engine import IDENTITY_AMBIGUOUS, SYNCING
from app.services.passive_transfer.event_capture import (
    AGREED,
    COMPLETED,
    OFFERED,
    PENDING,
)
from app.services.passive_transfer.learning_bridge import bridge_verified_events
from app.services.passive_transfer.sources import SaveFacts, TransferObservation
from app.services.save_discovery import DiscoveryResult, SaveCandidate


def _obs(**overrides) -> TransferObservation:
    base = dict(
        source_type="SIMULATED_chain",
        evidence_class="OBSERVED_FACT",
        player_uid="1001",
        player_name="模拟球员",
        from_club_uid="10",
        from_club_name="卖方俱乐部",
        to_club_uid="20",
        to_club_name="买方俱乐部",
        status=PENDING,
        transfer_type=None,
        transfer_date=date(2027, 7, 1),
        fee=None,
        currency=None,
        confidence="medium",
        verification_status="UNVERIFIED",
        evidence_key="sim-evidence-1",
        payload={"simulated": True},
    )
    base.update(overrides)
    return TransferObservation(**base)


def _capture(db: Session, save: FmSave, observations: list[TransferObservation], scope="scope-A"):
    engine = GlobalTransferEventCaptureEngine(db)
    result = engine.capture(fm_save_id=save.id, scope_key=scope, observations=observations)
    db.commit()
    return result


def test_capture_creates_event_transition_and_evidence(db: Session, save: FmSave) -> None:
    result = _capture(db, save, [_obs()])
    assert result.created == 1
    event = db.scalar(select(GlobalTransferEvent))
    assert event is not None
    assert event.transaction_status == PENDING
    assert event.verification_status == "UNVERIFIED"
    # 未知字段必须保持 NULL，不得补造金额
    assert event.transfer_fee_original is None
    assert event.currency is None
    assert event.transfer_type is None
    transitions = list(db.scalars(select(GlobalTransferEventTransition)))
    assert [(t.from_status, t.to_status) for t in transitions] == [(None, PENDING)]
    assert db.scalar(select(GlobalTransferEvidence)) is not None


def test_repeat_scan_is_idempotent(db: Session, save: FmSave) -> None:
    _capture(db, save, [_obs()])
    second = _capture(db, save, [_obs()])
    assert second.created == 0
    assert second.evidence_added == 0
    assert second.transitions_added == 0
    assert len(list(db.scalars(select(GlobalTransferEvent)))) == 1
    assert len(list(db.scalars(select(GlobalTransferEventTransition)))) == 1


def test_observed_fact_cannot_reach_completed(db: Session, save: FmSave) -> None:
    _capture(db, save, [_obs()])
    # 合同链/页面候选声称完成，但证据等级不足 → 不得升级
    result = _capture(
        db,
        save,
        [
            _obs(
                status=COMPLETED,
                evidence_key="sim-claimed-complete",
                verification_status="UNVERIFIED",
                evidence_class="OBSERVED_FACT",
            )
        ],
    )
    assert result.rejected_final == 1
    event = db.scalar(select(GlobalTransferEvent))
    assert event.transaction_status == PENDING
    assert event.verification_status == "UNVERIFIED"


def test_verified_real_fact_can_complete(db: Session, save: FmSave) -> None:
    _capture(db, save, [_obs()])
    result = _capture(
        db,
        save,
        [
            _obs(
                status=COMPLETED,
                transfer_type="permanent",
                fee=12_000_000.0,
                currency="EUR",
                evidence_key="sim-verified-complete",
                verification_status="VERIFIED",
                evidence_class="REAL_FACT",
                source_type="SIMULATED_page",
            )
        ],
    )
    assert result.promoted_to_final == 1
    event = db.scalar(select(GlobalTransferEvent))
    assert event.transaction_status == COMPLETED
    assert event.verification_status == "VERIFIED"
    assert event.transfer_fee_original == 12_000_000.0
    # 状态历史必须保留旧的 PENDING
    statuses = [t.to_status for t in db.scalars(select(GlobalTransferEventTransition))]
    assert statuses == [PENDING, COMPLETED]


def test_forward_only_state_machine(db: Session, save: FmSave) -> None:
    _capture(db, save, [_obs(status=AGREED)])
    # 试图回退到 OFFERED：不允许
    result = _capture(db, save, [_obs(status=OFFERED, evidence_key="sim-late-offer")])
    event = db.scalar(select(GlobalTransferEvent))
    assert event.transaction_status == AGREED
    assert result.transitions_added == 0


def test_bilateral_merge_marks_event(db: Session, save: FmSave) -> None:
    _capture(db, save, [_obs(source_type="SIMULATED_buyer")])
    _capture(
        db,
        save,
        [
            _obs(
                source_type="SIMULATED_seller",
                evidence_key="sim-seller-side",
                player_name="模拟球员(卖方视角)",
            )
        ],
    )
    event = db.scalar(select(GlobalTransferEvent))
    assert event.is_bilateral is True
    assert event.evidence_count == 2
    # 名称冲突必须保留原值并记录冲突，不能静默覆盖
    assert event.player_name_original == "模拟球员"
    assert "conflicts" in event.conflict_json


def test_learning_bridge_requires_identity_and_type(db: Session, save: FmSave) -> None:
    player = Player(full_name="模拟球员", normalized_name="模拟球员")
    db.add(player)
    db.flush()
    instance = PlayerInstance(
        player_id=player.id, fm_save_id=save.id, save_local_uid="1001", uid_occurrence=0
    )
    db.add(instance)
    db.add(Club(fm_save_id=save.id, uid="10", name="卖方俱乐部"))
    db.add(Club(fm_save_id=save.id, uid="20", name="买方俱乐部"))
    db.commit()

    _capture(
        db,
        save,
        [
            _obs(
                status=COMPLETED,
                transfer_type="permanent",
                evidence_key="sim-complete-for-learning",
                verification_status="VERIFIED",
                evidence_class="REAL_FACT",
                source_type="SIMULATED_page",
            )
        ],
    )
    summary = bridge_verified_events(db, fm_save_id=save.id, game_date=date(2027, 8, 1))
    db.commit()
    assert summary["eligible_events"] == 1
    assert summary["written_transfers"] == 1
    transfer = db.scalar(select(Transfer))
    assert transfer is not None
    assert transfer.source == "passive_sync"
    assert transfer.status == "completed"
    # 学习事件由既有引擎生成，且必须是 learning_eligible
    events = list(db.scalars(select(TransferLearningEvent)))
    assert events, "已验证成交必须进入学习事件"
    assert all(event.learning_eligible for event in events)


def test_learning_bridge_skips_unknown_type(db: Session, save: FmSave) -> None:
    _capture(
        db,
        save,
        [
            _obs(
                status=COMPLETED,
                transfer_type=None,
                evidence_key="sim-complete-no-type",
                verification_status="VERIFIED",
                evidence_class="REAL_FACT",
            )
        ],
    )
    summary = bridge_verified_events(db, fm_save_id=save.id, game_date=None)
    assert summary["written_transfers"] == 0
    assert summary["skipped_no_transfer_type"] == 1
    assert db.scalar(select(Transfer)) is None


# --------------------------------------------------------------------------- 引擎


class _StubDiscovery:
    def __init__(self, candidates: tuple[SaveCandidate, ...], current: SaveCandidate | None = None):
        self._result = DiscoveryResult(
            candidates=candidates,
            current=current,
            most_likely=candidates[0] if candidates else None,
            identity_status="ambiguous" if len(candidates) > 1 else "unique_candidate",
            confidence="low",
            game_running=True,
            scanned_directories=("stub",),
            reasons=("SIMULATED discovery",),
            discovered_at=datetime(2027, 8, 1),
        )

    def discover(self) -> DiscoveryResult:
        return self._result


def _candidate(name: str, path: str) -> SaveCandidate:
    return SaveCandidate(
        path=Path(path),
        size_bytes=1024,
        modified_at=datetime(2027, 8, 1, 12, 0, 0),
        created_at=None,
        directory_kind="documents",
        is_rolling_backup=False,
        is_locked=False,
        header_hex=None,
        header_fingerprint="aa",
        content_hash=None,
        game="FM27",
        build="27.1.0",
        save_name=name,
        game_date="2027-08-01",
        metadata_status="ok",
    )


def _facts() -> SaveFacts:
    return SaveFacts(
        game_build="27.1.0",
        game_date=date(2027, 8, 1),
        save_name="模拟存档",
        clubs={"10": "卖方俱乐部", "20": "买方俱乐部"},
        managed_club_uids=("20",),
        managed_club_nation_id=None,
        player_names={"1001": "模拟球员"},
        observations=[_obs(evidence_key="sim-engine-evidence")],
        stats={"clubs": 2, "observations_total": 1},
        fingerprint="fp-1",
    )


def _engine(db: Session, discovery: _StubDiscovery, *, active_save: str | None = None, counter=None):
    class _Snapshot:
        verified = True
        snapshot_path = "stub-snapshot.fm"
        sha256 = "deadbeef"

    return BackgroundTransferIntelligenceEngine(
        db,
        config=BackgroundSyncConfig(
            active_save_path=active_save,
            snapshot_dir=Path("stub-snapshots"),
            min_interval_seconds=1,
            max_interval_seconds=10,
        ),
        discovery_factory=lambda: discovery,
        snapshot_service_factory=lambda path: SimpleNamespace(
            create_snapshot=lambda candidate_path, reason=None: _Snapshot()
        ),
        facts_reader=lambda path, **kwargs: _facts(),
        process_lister=lambda: [{"name": "fm.exe", "pid": 4321}],
        cpu_tracker=SimpleNamespace(rate=lambda pid: None),
    )


def test_engine_ambiguous_identity_does_not_write(db: Session) -> None:
    discovery = _StubDiscovery(
        (_candidate("存档A", Path("C:/saves/a.fm")), _candidate("存档B", Path("C:/saves/b.fm")))
    )
    result = _engine(db, discovery).tick()
    assert result["phase"] == IDENTITY_AMBIGUOUS
    assert db.scalar(select(GlobalTransferEvent)) is None
    assert db.scalar(select(Club)) is None


def test_engine_writes_when_identity_confirmed_and_is_incremental(db: Session) -> None:
    discovery = _StubDiscovery((_candidate("存档A", "C:/saves/a.fm"),))
    engine = _engine(db, discovery, active_save="C:/saves/a.fm")
    first = engine.tick()
    assert first["phase"] == SYNCING
    assert first["capture"]["created"] == 1
    assert db.scalar(select(GlobalTransferEvent)) is not None
    # 第二次：文件未变化 → 不重复读取、不重复写
    second = engine.tick()
    assert second["phase"] != SYNCING
    assert len(list(db.scalars(select(GlobalTransferEvent)))) == 1


def test_engine_waits_for_game(db: Session) -> None:
    discovery = _StubDiscovery((_candidate("存档A", "C:/saves/a.fm"),))
    engine = BackgroundTransferIntelligenceEngine(
        db,
        discovery_factory=lambda: discovery,
        process_lister=lambda: [],
        cpu_tracker=SimpleNamespace(rate=lambda pid: None),
    )
    result = engine.tick()
    assert result["game_running"] is False
    assert result["phase"] == "WAITING_FOR_GAME"
