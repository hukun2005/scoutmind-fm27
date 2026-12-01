"""V4.5.0 真实存档流水线单元测试。

这些测试只使用临时目录与合成数据，**不读取真实存档**，也不把合成结果当作真实验证。
真实存档验收由 ``scripts/fmsave_real_save_probe.py`` 单独执行并输出证据文件。
"""

from __future__ import annotations

import os
import shutil
import time
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from app.models import ContractEvent, FmSave, SaveSnapshot
from app.services.contract_events import (
    NOT_VERIFIED,
    PARTIALLY_VERIFIED,
    ChainRecord,
    ContractChainInput,
    ContractEventType,
    derive_contract_events,
    event_type_counts,
    summarize_chains,
)
from app.services.contract_history import ingest_events, persist_contract_chains, record_snapshot
from app.services.save_discovery import SaveDiscoveryService, is_rolling_backup
from app.services.save_snapshot import SaveSnapshotResult, SaveSnapshotService
from app.services.save_watch import SaveWatchService


# --------------------------------------------------------------------------- 工具


def _write_save(path: Path, payload: bytes = b"FM27-SAVE-DATA" * 64) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return path


def _set_mtime(path: Path, when: float) -> None:
    os.utime(path, (when, when))


def _verified_snapshot(tmp_path: Path, source: Path) -> SaveSnapshotResult:
    service = SaveSnapshotService(tmp_path / "snapshots", stability_seconds=0)
    result = service.create_snapshot(source)
    assert result.status == "verified", result.reasons
    return result


# --------------------------------------------------------------------------- 发现


def test_discovery_unique_candidate_and_rolling_backup(tmp_path: Path) -> None:
    games = tmp_path / "games"
    current = _write_save(games / "career-a.fm")
    backup = _write_save(games / "last save overwrite backup.fm", b"backup")
    _write_save(games / "notes.txt", b"not a save")

    result = SaveDiscoveryService(directories=[games]).discover()

    assert result.identity_status == "unique_candidate"
    assert result.current is not None
    assert result.current.path == current
    assert is_rolling_backup(backup) is True
    names = {candidate.path.name for candidate in result.candidates}
    assert names == {current.name, backup.name}
    assert next(c for c in result.candidates if c.path == backup).is_rolling_backup


def test_discovery_multiple_candidates_is_ambiguous(tmp_path: Path) -> None:
    games = tmp_path / "games"
    older = _write_save(games / "older.fm")
    newer = _write_save(games / "newer.fm")
    now = time.time()
    _set_mtime(older, now - 600)
    _set_mtime(newer, now - 60)

    result = SaveDiscoveryService(directories=[games]).discover()

    assert result.identity_status == "ambiguous"
    assert result.current is None
    assert result.most_likely is not None
    assert result.most_likely.path == newer
    assert any("无法仅凭文件证据唯一确定" in reason for reason in result.reasons)


# --------------------------------------------------------------------------- 快照


def test_snapshot_is_hash_verified_and_leaves_source_untouched(tmp_path: Path) -> None:
    source = _write_save(tmp_path / "games" / "career.fm", b"A" * 4096)
    before = (source.stat().st_size, source.stat().st_mtime_ns, source.read_bytes())

    result = _verified_snapshot(tmp_path, source)

    assert result.snapshot_path is not None
    snapshot_path = Path(result.snapshot_path)
    assert snapshot_path.read_bytes() == before[2]
    assert result.size_bytes == before[0]
    assert (source.stat().st_size, source.stat().st_mtime_ns, source.read_bytes()) == before
    assert result.manifest_path is not None
    assert Path(result.manifest_path).is_file()


def test_snapshot_retries_and_discards_inconsistent_copy(tmp_path: Path) -> None:
    source = _write_save(tmp_path / "games" / "career.fm", b"B" * 2048)

    def unstable_copy(src: Path, dst: Path) -> None:
        shutil.copyfile(src, dst)
        with src.open("ab") as handle:
            handle.write(b"game-is-still-writing")

    service = SaveSnapshotService(
        tmp_path / "snapshots",
        stability_seconds=0,
        max_attempts=2,
        _copy_hook=unstable_copy,
    )
    result = service.create_snapshot(source)

    assert result.status == "inconsistent"
    assert result.snapshot_path is None
    assert result.attempts == 2
    assert not list((tmp_path / "snapshots").rglob("*.fm"))
    assert not list((tmp_path / "snapshots").rglob("*.partial"))


def test_snapshot_missing_source_is_blocked(tmp_path: Path) -> None:
    service = SaveSnapshotService(tmp_path / "snapshots", stability_seconds=0)
    result = service.create_snapshot(tmp_path / "missing.fm")
    assert result.status == "source_missing"
    assert result.snapshot_path is None


def test_snapshot_cleanup_only_removes_own_snapshots(tmp_path: Path) -> None:
    source = _write_save(tmp_path / "games" / "career.fm", b"C" * 1024)
    service = SaveSnapshotService(tmp_path / "snapshots", stability_seconds=0, keep_latest=1)
    first = service.create_snapshot(source)
    time.sleep(0.01)
    second = service.create_snapshot(source)
    assert first.verified and second.verified

    removed = service.cleanup()

    assert any(Path(path).name == Path(first.snapshot_path).name for path in removed)
    assert Path(second.snapshot_path).exists()
    assert source.exists()


# --------------------------------------------------------------------------- 监控


def test_watch_emits_baseline_then_snapshot_then_unchanged(tmp_path: Path) -> None:
    games = tmp_path / "games"
    source = _write_save(games / "career.fm", b"D" * 1024)
    discovery = SaveDiscoveryService(directories=[games])
    snapshot_service = SaveSnapshotService(tmp_path / "snapshots", stability_seconds=0)
    watch = SaveWatchService(discovery, snapshot_service, interval_seconds=0.1)

    baseline = watch.poll()
    assert [event.kind for event in baseline] == ["baseline"]

    source.write_bytes(b"E" * 2048)
    created = watch.poll()
    assert [event.kind for event in created] == ["snapshot_created"]
    assert created[0].sha256

    unchanged = watch.poll()
    assert [event.kind for event in unchanged] == ["unchanged"]


def test_watch_state_resumes_after_restart(tmp_path: Path) -> None:
    games = tmp_path / "games"
    source = _write_save(games / "career.fm", b"H" * 1024)
    state = tmp_path / "watch-state.json"
    discovery = SaveDiscoveryService(directories=[games])
    snapshot_service = SaveSnapshotService(tmp_path / "snapshots", stability_seconds=0)

    first = SaveWatchService(discovery, snapshot_service, state_path=state)
    assert [event.kind for event in first.poll()] == ["baseline"]
    assert state.is_file()

    # 模拟进程重启：新实例必须从持久化基线继续，而不是再次全量 baseline。
    second = SaveWatchService(discovery, snapshot_service, state_path=state)
    source.write_bytes(b"I" * 2048)
    events = second.poll()
    assert [event.kind for event in events] == ["snapshot_created"]


# --------------------------------------------------------------------------- 合同事件


def _chain_item(**overrides) -> ContractChainInput:
    base = dict(
        player_uid=1001,
        player_name="测试球员",
        club_uid=20,
        club_name="乙俱乐部",
        wage=5000.0,
        start=date(2023, 7, 1),
        end=date(2026, 6, 30),
        kind="FULL_TIME",
        chain=(
            ChainRecord(club_uid=10, club_name="甲俱乐部", start=date(2020, 7, 1), end=date(2023, 6, 30), has_terms=True),
            ChainRecord(club_uid=20, club_name="乙俱乐部", start=date(2023, 7, 1), end=date(2026, 6, 30), has_terms=True),
        ),
    )
    base.update(overrides)
    return ContractChainInput(**base)


def test_chain_events_never_become_transfers_and_fees_stay_null() -> None:
    events = derive_contract_events(
        _chain_item(),
        game_date=date(2026, 1, 1),
        known_player_uids={1001},
        known_club_uids={10, 20},
    )
    types = [event.event_type for event in events]
    assert ContractEventType.CONTRACT_STARTED in types
    assert ContractEventType.CLUB_CHANGED in types
    assert not any(
        event.event_type in {ContractEventType.TRANSFER_AGREED, ContractEventType.TRANSFER_COMPLETED}
        for event in events
    )
    assert all(event.fee_amount is None for event in events)
    club_change = next(event for event in events if event.event_type == ContractEventType.CLUB_CHANGED)
    assert club_change.from_club_uid == 10
    assert club_change.to_club_uid == 20
    assert club_change.event_date is None
    assert club_change.verification_status == PARTIALLY_VERIFIED
    assert "不能证明转会完成" in "；".join(club_change.reasons)


def test_chain_renewal_future_contract_and_loan_are_separate_events() -> None:
    chain = (
        ChainRecord(club_uid=20, start=date(2023, 7, 1), end=date(2026, 6, 30), has_terms=True),
        ChainRecord(club_uid=20, start=date(2025, 7, 1), end=date(2030, 6, 30), has_terms=True),
        ChainRecord(club_uid=30, start=date(2027, 7, 1), end=date(2030, 6, 30), has_terms=True),
    )
    item = _chain_item(chain=chain, on_loan=True, loan_parent_club_uid=20, loan_start=date(2025, 8, 1), loan_end=date(2026, 5, 31))
    events = derive_contract_events(item, game_date=date(2026, 1, 1))

    types = [event.event_type for event in events]
    assert ContractEventType.CONTRACT_RENEWED in types
    assert ContractEventType.PRE_CONTRACT_SIGNED in types
    loan = next(event for event in events if event.event_type == ContractEventType.LOAN_STARTED)
    assert loan.event_date == date(2025, 8, 1)
    assert loan.from_club_uid == 20
    assert loan.fee_amount is None
    # 租借结束日期（2026-05-31）晚于游戏日期（2026-01-01），不得提前宣告结束。
    assert ContractEventType.LOAN_ENDED not in types
    assert not any(
        event.event_type in {ContractEventType.TRANSFER_AGREED, ContractEventType.TRANSFER_COMPLETED}
        for event in events
    )


def test_same_start_date_multiple_clubs_is_unknown_not_transfer() -> None:
    same_day = date(2027, 8, 1)
    chain = tuple(
        ChainRecord(club_uid=club, start=same_day, end=date(2030, 6, 30), has_terms=True)
        for club in (101, 102, 103, 104)
    )
    events = derive_contract_events(_chain_item(chain=chain), game_date=date(2027, 8, 24))
    assert events
    assert all(event.event_type == ContractEventType.UNKNOWN_EVENT for event in events)
    assert all(event.fee_amount is None for event in events)
    assert any("多个不同俱乐部" in "；".join(event.reasons) for event in events)


def test_missing_fields_stay_null_and_unverified() -> None:
    item = ContractChainInput(
        player_uid=None,
        player_name=None,
        club_uid=None,
        start=date(2025, 1, 1),
        chain=(ChainRecord(club_uid=None, start=None, end=None, wage=None),),
    )
    events = derive_contract_events(item, game_date=date(2026, 1, 1))
    assert events
    assert events[0].event_type == ContractEventType.UNKNOWN_EVENT
    assert events[0].verification_status == NOT_VERIFIED
    assert events[0].fee_amount is None
    assert events[0].to_club_uid is None


def test_summarize_chains_reports_completeness_without_zero_filling() -> None:
    item = _chain_item()
    summary = summarize_chains([item], game_date=date(2026, 1, 1))
    assert summary["players_with_chain"] == 1
    assert summary["chain_records_total"] == 2
    assert summary["field_counts"]["end"] == 1
    assert summary["field_ratio"]["end"] == 1.0
    assert summary["multi_club_players"] == 1


def test_event_type_counts_flags_transfer_events_from_chain() -> None:
    events = derive_contract_events(_chain_item(), game_date=date(2026, 1, 1))
    counts = event_type_counts(events)
    assert counts["transfer_events_from_chain"] == 0
    assert counts["by_category"]["contract"] >= 1


# --------------------------------------------------------------------------- 持久化与 API


def test_persistence_is_idempotent_and_rejects_fake_fees(db, save: FmSave, tmp_path: Path) -> None:
    source = _write_save(tmp_path / "games" / "career.fm", b"F" * 1024)
    snapshot = _verified_snapshot(tmp_path, source)
    item = _chain_item()

    first = persist_contract_chains(
        db,
        save=save,
        snapshot=snapshot,
        items=[item],
        game_date=date(2026, 1, 1),
        known_player_uids={1001},
        known_club_uids={10, 20},
        game_build="27.1.0+0",
    )
    db.commit()
    second = persist_contract_chains(
        db,
        save=save,
        snapshot=snapshot,
        items=[item],
        game_date=date(2026, 1, 1),
        known_player_uids={1001},
        known_club_uids={10, 20},
    )
    db.commit()

    assert first["write"]["inserted"] > 0
    assert second["write"]["inserted"] == 0
    assert db.query(ContractEvent).count() == first["write"]["inserted"]
    assert db.query(SaveSnapshot).count() == 1
    assert db.query(ContractEvent).filter(ContractEvent.fee_amount.is_not(None)).count() == 0

    # 伪造转会费必须被服务层拒绝，而不是静默写入。
    event = derive_contract_events(item, game_date=date(2026, 1, 1))[0]
    forged = type(event)(**{**event.__dict__, "fee_amount": 123.0})
    with pytest.raises(ValueError):
        ingest_events(db, save=save, snapshot_row=None, events=[forged])


def test_contract_history_api_returns_events(client, db, save: FmSave, tmp_path: Path) -> None:
    source = _write_save(tmp_path / "games" / "career.fm", b"G" * 1024)
    snapshot = _verified_snapshot(tmp_path, source)
    persist_contract_chains(
        db,
        save=save,
        snapshot=snapshot,
        items=[_chain_item()],
        game_date=date(2026, 1, 1),
    )
    db.commit()

    response = client.get("/api/v1/contract-history/events")
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] >= 1
    assert all(item["fee_amount"] is None for item in payload["items"])

    summary = client.get("/api/v1/contract-history/summary").json()
    assert summary["transfer_events_from_contract_chain"] == 0
    assert summary["events_with_known_fee"] == 0
