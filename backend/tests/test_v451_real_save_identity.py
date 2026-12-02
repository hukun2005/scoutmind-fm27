"""V4.5.1 存档身份、合同字段验证、转会还原与监控宿主测试。

全部使用临时目录与合成数据；真实 FM27 验收由 ``scripts/v451_real_save_audit.py``
单独执行并在报告中标记为真实证据。
"""

from __future__ import annotations

import time
from datetime import date, datetime, timezone
from pathlib import Path

from app.models import (
    ContractEvent,
    FmSave,
    ReconstructedTransferEvent,
    SaveBindingRecord,
    TransferEvidenceRecord,
)
from app.services.club_contract_profile import (
    DERIVED,
    INFERRED,
    assert_not_fact_layer,
    build_club_profiles,
)
from app.services.contract_events import ChainRecord, ContractChainInput, ContractEventType, derive_contract_events
from app.services.contract_verification import (
    BURST_LOAN,
    BURST_PARSE_SUSPECT,
    BURST_PRE_CONTRACT,
    BURST_SAME_CLUB_DUPLICATE,
    GameUIContractEvidence,
    INVALID,
    PARTIALLY_VERIFIED,
    UNKNOWN,
    VERIFIED,
    audit_same_start_bursts,
    select_verification_samples,
    verify_contract_sample,
)
from app.services.reconstruction_store import persist_reconstruction, record_binding
from app.services.save_discovery import SaveCandidate, SaveDiscoveryService
from app.services.save_identity_binding import (
    AMBIGUOUS,
    MISMATCHED,
    STALE,
    VERIFIED as IDENTITY_VERIFIED,
    ManagerCareerIdentity,
    RuntimeSaveMatcher,
    RuntimeSessionIdentity,
    resolve_save_scope,
)
from app.services.save_snapshot import SaveSnapshotService
from app.services.save_watch import SaveWatchService
from app.services.save_watch_supervisor import (
    PHASE_COMPLETED,
    PHASE_IDENTITY_CONFLICT,
    PHASE_READ_FAILED,
    SaveWatchSupervisor,
    chain_fingerprints,
    diff_chain_fingerprints,
)
from app.services.transfer_reconstruction import (
    EvidenceSource,
    HistoricalTransferReconstructionEngine,
    PARTIALLY_VERIFIED as TRANSFER_PARTIAL,
    TransferEvidence,
    VERIFIED as TRANSFER_VERIFIED,
)


# --------------------------------------------------------------------------- 身份


def _candidate(
    tmp_path: Path,
    *,
    name: str = "career-a.fm",
    save_name: str = "Save A",
    build: str = "27.1.0+2505117",
    game_date: str = "2027-08-24",
    header: str = "a" * 64,
    content_hash: str | None = None,
    size: int = 1024,
    modified: float | None = None,
    metadata_status: str = "ok",
) -> SaveCandidate:
    path = tmp_path / name
    return SaveCandidate(
        path=path,
        size_bytes=size,
        modified_at=datetime.fromtimestamp(modified or time.time(), tz=timezone.utc),
        created_at=None,
        directory_kind="explicit",
        is_rolling_backup=False,
        is_locked=False,
        header_hex=header,
        header_fingerprint=header,
        content_hash=content_hash,
        save_name=save_name,
        build=build,
        game_date=game_date,
        metadata_status=metadata_status,
        confidence="medium",
    )


def _discovery(*candidates: SaveCandidate):
    from app.services.save_discovery import DiscoveryResult

    return DiscoveryResult(
        candidates=tuple(candidates),
        current=None,
        most_likely=candidates[0] if candidates else None,
        identity_status="ambiguous",
        confidence="low",
        game_running=True,
        scanned_directories=(),
        reasons=(),
        discovered_at=datetime.now(timezone.utc),
    )


def _runtime(**overrides) -> RuntimeSessionIdentity:
    base = dict(
        available=True,
        game_build="27.1.0+2505117",
        game_date="2027-08-24",
        manager_uid="m-1",
        manager_name="Hu Kun",
        club_uid="c-10",
        club_name="Everton",
        loaded_save_name="Save A",
        source="reader",
    )
    base.update(overrides)
    return RuntimeSessionIdentity(**base)


def test_single_candidate_with_metadata_is_verified(tmp_path: Path) -> None:
    candidate = _candidate(tmp_path)
    result = RuntimeSaveMatcher().match(_discovery(candidate))

    assert result.status == IDENTITY_VERIFIED
    assert result.can_auto_write is True
    assert result.selected is not None


def test_multiple_candidates_without_runtime_is_ambiguous(tmp_path: Path) -> None:
    first = _candidate(tmp_path, name="a.fm", modified=time.time() - 600)
    second = _candidate(tmp_path, name="b.fm", save_name="Save B", header="b" * 64)
    result = RuntimeSaveMatcher().match(_discovery(first, second))

    assert result.status == AMBIGUOUS
    assert result.selected is None
    assert result.can_auto_write is False
    assert result.can_read_only is True
    assert any("修改时间" in reason for reason in result.reasons)
    assert any("禁止自动选择" in item for item in result.write_blockers)


def test_same_file_name_different_saves_have_different_logical_keys(tmp_path: Path) -> None:
    first = _candidate(tmp_path, save_name="Career", header="1" * 64, content_hash="x" * 64)
    second = _candidate(tmp_path, save_name="Career", header="2" * 64, content_hash="y" * 64)
    matcher = RuntimeSaveMatcher()

    result = matcher.match(_discovery(first, second), _runtime(loaded_save_name="Career"))

    # 文件名与存档名相同、运行时字段也相同：必须保持歧义，不能随便选一个。
    assert result.status == AMBIGUOUS
    assert first.header_fingerprint != second.header_fingerprint


def test_manager_and_club_fields_disambiguate_same_name_saves(tmp_path: Path) -> None:
    first = _candidate(tmp_path, name="a.fm", save_name="Career", content_hash="a" * 64)
    second = _candidate(tmp_path, name="b.fm", save_name="Career", content_hash="b" * 64)
    contexts = {
        str(first.path): {"manager_uid": "m-1", "manager_name": "Hu Kun", "club_uid": "c-10", "club_name": "Everton"},
        str(second.path): {"manager_uid": "m-2", "manager_name": "Other", "club_uid": "c-20", "club_name": "Beijing"},
    }
    result = RuntimeSaveMatcher().match(
        _discovery(first, second),
        _runtime(loaded_save_name="Career"),
        save_contexts=contexts,
    )

    assert result.status == IDENTITY_VERIFIED
    assert result.selected is not None
    assert result.selected.candidate.path == first.path
    assert result.selected.independent_matches >= 2


def test_a_b_a_switch_keeps_isolated_logical_keys(tmp_path: Path) -> None:
    save_a = _candidate(tmp_path, name="a.fm", save_name="Save A", content_hash="a" * 64)
    save_b = _candidate(
        tmp_path,
        name="b.fm",
        save_name="Save B",
        game_date="2026-05-01",
        header="b" * 64,
        content_hash="b" * 64,
    )
    discovery = _discovery(save_a, save_b)
    matcher = RuntimeSaveMatcher()

    first_a = matcher.match(discovery, _runtime(loaded_save_name="Save A"))
    first_b = matcher.match(
        discovery,
        _runtime(
            loaded_save_name="Save B",
            game_date="2026-05-01",
            manager_uid="m-2",
            manager_name="Other",
            club_uid="c-20",
            club_name="Beijing",
        ),
    )
    back_to_a = matcher.match(discovery, _runtime(loaded_save_name="Save A"))

    assert first_a.status == IDENTITY_VERIFIED
    assert first_b.status == IDENTITY_VERIFIED
    assert back_to_a.status == IDENTITY_VERIFIED
    assert first_a.logical_key == back_to_a.logical_key
    assert first_a.logical_key != first_b.logical_key
    assert resolve_save_scope(first_a)["logical_key"] != resolve_save_scope(first_b)["logical_key"]


def test_manager_club_change_keeps_save_identity_but_changes_career(tmp_path: Path) -> None:
    candidate = _candidate(tmp_path)
    matcher = RuntimeSaveMatcher()
    before = matcher.match(
        _discovery(candidate),
        _runtime(club_uid="c-10", club_name="Everton"),
        career=ManagerCareerIdentity(manager_uid="m-1", club_uid="c-10", club_name="Everton"),
    )
    after = matcher.match(
        _discovery(candidate),
        _runtime(club_uid="c-99", club_name="New Club"),
        career=ManagerCareerIdentity(manager_uid="m-1", club_uid="c-99", club_name="New Club"),
    )

    assert before.logical_key == after.logical_key
    assert resolve_save_scope(before)["career_key"] != resolve_save_scope(after)["career_key"]


def test_runtime_contradiction_is_mismatched(tmp_path: Path) -> None:
    first = _candidate(tmp_path, name="a.fm", save_name="Save A")
    second = _candidate(tmp_path, name="b.fm", save_name="Save B", game_date="2020-01-01", header="b" * 64)
    result = RuntimeSaveMatcher().match(
        _discovery(first, second),
        _runtime(loaded_save_name="Totally Different", game_date="1999-01-01", game_build="9.9"),
    )

    assert result.status == MISMATCHED
    assert result.can_auto_write is False
    assert result.can_read_only is False


def test_content_change_marks_stale(tmp_path: Path) -> None:
    candidate = _candidate(tmp_path, content_hash="new" * 16)
    matcher = RuntimeSaveMatcher(
        previous_logical_key="si:v1:old",
        previous_path=str(candidate.path),
        previous_sha256="old" * 16,
    )
    result = matcher.match(_discovery(candidate), _runtime())

    assert result.status == STALE
    assert result.can_auto_write is False
    assert result.stale_reason == "content_changed"


def test_saving_same_career_keeps_logical_key_but_changes_file_key(tmp_path: Path) -> None:
    before = _candidate(tmp_path, content_hash="1" * 64)
    after = _candidate(tmp_path, content_hash="2" * 64)
    from app.services.save_identity_binding import save_identity

    identity_before = save_identity(before)
    identity_after = save_identity(after)

    assert identity_before.logical_key == identity_after.logical_key
    assert identity_before.file.file_key != identity_after.file.file_key


# --------------------------------------------------------------------------- 合同字段验证


def _item(**overrides) -> ContractChainInput:
    base = dict(
        player_uid=1001,
        player_name="Player One",
        club_uid=20,
        club_name="Club B",
        wage=5000.0,
        start=date(2023, 7, 1),
        end=date(2026, 6, 30),
        kind="FULL_TIME",
        clauses=("release:1000000",),
        event_count=2,
        chain=(
            ChainRecord(club_uid=10, club_name="Club A", start=date(2020, 7, 1), end=date(2023, 6, 30)),
            ChainRecord(club_uid=20, club_name="Club B", start=date(2023, 7, 1), end=date(2026, 6, 30)),
        ),
    )
    base.update(overrides)
    return ContractChainInput(**base)


def test_fmsave_only_fields_are_partially_verified_not_verified() -> None:
    sample = verify_contract_sample(
        _item(),
        known_player_uids={1001},
        known_club_uids={10, 20},
        game_date=date(2026, 1, 1),
    )
    assert sample.status_for("player_uid") == PARTIALLY_VERIFIED
    assert sample.status_for("contract_start") == PARTIALLY_VERIFIED
    assert all(field.status != VERIFIED for field in sample.fields)


def test_ui_evidence_upgrades_matching_fields_and_flags_mismatch() -> None:
    sample = verify_contract_sample(
        _item(),
        known_player_uids={1001},
        known_club_uids={10, 20},
        ui=GameUIContractEvidence(
            player_uid="1001",
            club_uid="20",
            contract_start=date(2023, 7, 1),
            wage=6000.0,
        ),
    )
    assert sample.status_for("player_uid") == VERIFIED
    assert sample.status_for("club_uid") == VERIFIED
    assert sample.status_for("contract_start") == VERIFIED
    assert sample.status_for("wage") == INVALID


def test_invalid_dates_and_negative_wage_are_invalid() -> None:
    sample = verify_contract_sample(
        _item(start=date(2026, 1, 1), end=date(2020, 1, 1), wage=-1.0),
        known_player_uids={1001},
        known_club_uids={10, 20},
    )
    assert sample.status_for("contract_start") == INVALID
    assert sample.status_for("wage") == INVALID


def test_missing_fields_are_unknown_not_zero() -> None:
    item = ContractChainInput(player_uid=None, player_name=None, club_uid=None, chain=())
    sample = verify_contract_sample(item)
    assert sample.status_for("player_uid") == UNKNOWN
    assert sample.status_for("wage") == UNKNOWN
    assert sample.status_for("contract_start") == UNKNOWN


def test_burst_audit_classifies_instead_of_calling_errors() -> None:
    day = date(2027, 8, 1)
    loan_item = _item(
        on_loan=True,
        loan_parent_club_uid=10,
        chain=tuple(
            ChainRecord(club_uid=club, start=day, end=date(2030, 6, 30)) for club in (10, 20, 30)
        ),
    )
    pre_contract = _item(
        chain=tuple(
            ChainRecord(club_uid=club, start=day, end=date(2030, 6, 30)) for club in (40, 50, 60)
        )
    )
    duplicate_day = date(2025, 8, 1)
    duplicate = _item(
        chain=(
            ChainRecord(club_uid=70, start=duplicate_day, end=date(2030, 6, 30)),
            ChainRecord(club_uid=70, start=duplicate_day, end=date(2030, 6, 30)),
            ChainRecord(club_uid=71, start=duplicate_day, end=date(2030, 6, 30)),
            ChainRecord(club_uid=72, start=duplicate_day, end=date(2030, 6, 30)),
        )
    )
    parse_day = date(2024, 8, 1)
    parse_suspect = _item(
        chain=(
            ChainRecord(club_uid=None, club_name=None, start=parse_day),
            ChainRecord(club_uid=81, start=parse_day),
            ChainRecord(club_uid=82, start=parse_day),
        )
    )

    audit = audit_same_start_bursts(
        [loan_item, pre_contract, duplicate, parse_suspect], game_date=date(2026, 1, 1)
    )
    categories = [entry["category"] for entry in audit["entries"]]
    assert BURST_LOAN in categories
    assert BURST_PRE_CONTRACT in categories
    assert BURST_SAME_CLUB_DUPLICATE in categories
    assert BURST_PARSE_SUSPECT in categories
    assert "错误" not in audit["note"].replace("不等于数据错误", "")


def test_sample_selection_reports_actual_coverage() -> None:
    items = [_item(player_uid=index) for index in range(5)]
    items.append(_item(player_uid=999, on_loan=True))
    selection = select_verification_samples(items, game_date=date(2026, 1, 1))
    coverage = selection.coverage
    assert coverage["primary"] == 6
    assert coverage["loans"] == 1
    assert coverage["multi_record"] == 6


# --------------------------------------------------------------------------- 转会还原


def _award_events():
    return derive_contract_events(
        _item(),
        game_date=date(2026, 1, 1),
        known_player_uids={1001},
        known_club_uids={10, 20},
    )


def test_contract_chain_alone_never_produces_transfers() -> None:
    result = HistoricalTransferReconstructionEngine().reconstruct(
        _award_events(), evidence=[], game_date=date(2026, 1, 1)
    )
    assert result.events == ()
    assert result.unmatched_club_changes >= 1
    assert result.counts["permanent_transfers"] == 0


def test_authoritative_evidence_with_date_and_fee_is_verified() -> None:
    evidence = TransferEvidence(
        source=EvidenceSource.FM27_TRANSFER_HISTORY.value,
        player_uid="1001",
        player_name="Player One",
        from_club_uid="10",
        to_club_uid="20",
        event_date=date(2023, 7, 1),
        fee_amount=5_000_000.0,
        fee_currency="EUR",
        transfer_kind="PERMANENT",
        reference="transfer-1",
    )
    result = HistoricalTransferReconstructionEngine().reconstruct(
        _award_events(), [evidence], game_date=date(2026, 1, 1)
    )
    assert len(result.events) == 1
    event = result.events[0]
    assert event.event_type == "TRANSFER_COMPLETED"
    assert event.verification_status == TRANSFER_VERIFIED
    assert event.fee_amount == 5_000_000.0
    assert result.counts["permanent_transfers"] == 1
    assert result.counts["verified_permanent_transfers"] == 1


def test_multiple_sources_for_same_transfer_are_merged_not_double_counted() -> None:
    history = TransferEvidence(
        source=EvidenceSource.FM27_TRANSFER_HISTORY.value,
        player_uid="1001",
        from_club_uid="10",
        to_club_uid="20",
        event_date=date(2023, 7, 1),
        fee_amount=5_000_000.0,
        transfer_kind="PERMANENT",
        reference="transfer-1",
    )
    ocr = TransferEvidence(
        source=EvidenceSource.OCR_SCREENSHOT.value,
        player_uid="1001",
        from_club_uid="10",
        to_club_uid="20",
        event_date=date(2023, 7, 1),
        transfer_kind="PERMANENT",
        reference="screenshot-1",
    )
    result = HistoricalTransferReconstructionEngine().reconstruct([], [history, ocr])
    assert len(result.events) == 1
    assert len(result.events[0].evidence) == 2
    assert result.counts["permanent_transfers"] == 1


def test_free_transfer_release_loan_and_unknown_fee_rules() -> None:
    free = TransferEvidence(
        source=EvidenceSource.FM27_TRANSFER_HISTORY.value,
        player_uid="1",
        from_club_uid="10",
        to_club_uid="20",
        event_date=date(2024, 1, 1),
        transfer_kind="FREE",
        reference="free-1",
    )
    released = TransferEvidence(
        source=EvidenceSource.OFFICIAL_EXTERNAL_SOURCE.value,
        player_uid="2",
        from_club_uid="10",
        event_date=date(2024, 2, 1),
        transfer_kind="RELEASED",
        reference="release-1",
    )
    loan = TransferEvidence(
        source=EvidenceSource.FM27_TRANSFER_HISTORY.value,
        player_uid="3",
        from_club_uid="10",
        to_club_uid="30",
        event_date=date(2024, 3, 1),
        transfer_kind="LOAN",
        reference="loan-1",
    )
    unknown_fee = TransferEvidence(
        source=EvidenceSource.FM27_TRANSFER_HISTORY.value,
        player_uid="4",
        from_club_uid="10",
        to_club_uid="40",
        event_date=date(2024, 4, 1),
        transfer_kind="PERMANENT",
        reference="perm-1",
    )
    result = HistoricalTransferReconstructionEngine().reconstruct(
        [], [free, released, loan, unknown_fee], game_date=date(2025, 1, 1)
    )
    by_player = {event.player_uid: event for event in result.events}
    assert by_player["1"].event_type == "FREE_TRANSFER"
    assert by_player["1"].fee_amount == 0.0
    assert by_player["2"].event_type == "RELEASED"
    assert by_player["2"].fee_amount == 0.0
    assert by_player["3"].event_type == "LOAN_STARTED"
    assert by_player["3"].fee_amount is None
    assert by_player["4"].event_type == "TRANSFER_COMPLETED"
    assert by_player["4"].fee_amount is None
    assert by_player["4"].verification_status == TRANSFER_PARTIAL


def test_conflicting_evidence_becomes_unknown_not_two_transfers() -> None:
    first = TransferEvidence(
        source=EvidenceSource.FM27_TRANSFER_HISTORY.value,
        player_uid="9",
        from_club_uid="10",
        to_club_uid="20",
        event_date=date(2024, 1, 1),
        transfer_kind="PERMANENT",
        reference="a",
    )
    second = TransferEvidence(
        source=EvidenceSource.OCR_SCREENSHOT.value,
        player_uid="9",
        from_club_uid="11",
        to_club_uid="20",
        event_date=date(2024, 1, 1),
        transfer_kind="PERMANENT",
        reference="b",
    )
    result = HistoricalTransferReconstructionEngine().reconstruct([], [first, second])
    assert len(result.events) == 1
    assert result.events[0].event_type == "UNKNOWN_EVENT"
    assert result.events[0].verification_status == "NOT_VERIFIED"
    assert result.counts["permanent_transfers"] == 0
    assert result.conflicts


# --------------------------------------------------------------------------- 持久化


def test_binding_and_reconstruction_persistence_is_idempotent(db, save: FmSave, tmp_path: Path) -> None:
    candidate = _candidate(tmp_path, content_hash="c" * 64)
    binding = RuntimeSaveMatcher().match(_discovery(candidate), _runtime())
    row = record_binding(db, binding, fm_save_id=save.id)
    db.commit()
    assert db.query(SaveBindingRecord).count() == 1
    assert row.logical_key

    evidence = TransferEvidence(
        source=EvidenceSource.FM27_TRANSFER_HISTORY.value,
        player_uid="1001",
        from_club_uid="10",
        to_club_uid="20",
        event_date=date(2023, 7, 1),
        fee_amount=1.0,
        transfer_kind="PERMANENT",
        reference="t-1",
    )
    result = HistoricalTransferReconstructionEngine().reconstruct([], [evidence])
    first = persist_reconstruction(db, save=save, result=result)
    db.commit()
    second = persist_reconstruction(db, save=save, result=result)
    db.commit()

    assert first["events"]["inserted"] == 1
    assert second["events"]["inserted"] == 0
    assert db.query(ReconstructedTransferEvent).count() == 1
    assert db.query(TransferEvidenceRecord).count() == 1
    # 合同链事件仍然为 0：转会事件没有混入 contract_events。
    assert db.query(ContractEvent).count() == 0


# --------------------------------------------------------------------------- 监控宿主


def _write_save(path: Path, payload: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return path


def _supervisor(tmp_path: Path, reader, *, identity_status: str | None = None) -> SaveWatchSupervisor:
    games = tmp_path / "games"
    discovery = SaveDiscoveryService(directories=[games], _process_names=[])
    snapshot_service = SaveSnapshotService(tmp_path / "snapshots", stability_seconds=0)
    watch = SaveWatchService(
        discovery,
        snapshot_service,
        interval_seconds=0,
        state_path=tmp_path / "watch-state.json",
    )
    return SaveWatchSupervisor(
        watch=watch,
        state_path=tmp_path / "supervisor-state.json",
        reader=reader,
        identity_status=identity_status,
    )


def test_supervisor_lifecycle_incremental_and_restart(tmp_path: Path) -> None:
    calls: list[int] = []

    def reader(path: Path):
        calls.append(1)
        payload = path.read_bytes()
        if payload.startswith(b"one"):
            start = date(2023, 7, 1)
        elif payload.startswith(b"two"):
            start = date(2024, 7, 1)
        else:
            start = date(2025, 7, 1)
        return [
            ContractChainInput(
                player_uid=1001,
                club_uid=20,
                start=start,
                end=date(2027, 6, 30),
                chain=(ChainRecord(club_uid=20, start=start, end=date(2027, 6, 30)),),
            )
        ]

    source = _write_save(tmp_path / "games" / "career.fm", b"one" * 100)
    supervisor = _supervisor(tmp_path, reader)
    baseline = supervisor.tick()
    assert baseline["phase"] == "WAITING_FOR_SAVE"

    source.write_bytes(b"two" * 200)
    completed = supervisor.tick()
    assert completed["phase"] == PHASE_COMPLETED
    assert completed["tracked_players"] == 1
    assert completed["last_diff"]["new_contracts"] == 1
    assert len(calls) == 1

    # 同一内容再次轮询：不重复读取。
    supervisor.tick()
    assert len(calls) == 1

    restarted = _supervisor(tmp_path, reader)
    assert restarted.status()["phase"] == "RECOVERING"
    restarted.tick()
    assert len(calls) == 1

    source.write_bytes(b"three" * 300)
    changed = restarted.tick()
    assert changed["phase"] == PHASE_COMPLETED
    assert changed["last_diff"]["new_contracts"] == 1
    assert len(calls) == 2


def test_supervisor_retries_failed_read(tmp_path: Path) -> None:
    state = {"fail": True}

    def reader(path: Path):
        if state["fail"]:
            raise RuntimeError("temporary read failure")
        return [ContractChainInput(player_uid=1, chain=(ChainRecord(club_uid=1, start=date(2024, 1, 1)),))]

    source = _write_save(tmp_path / "games" / "career.fm", b"one" * 100)
    supervisor = _supervisor(tmp_path, reader)
    supervisor.tick()
    source.write_bytes(b"two" * 200)
    failed = supervisor.tick()
    assert failed["phase"] == PHASE_READ_FAILED
    assert failed["consecutive_failures"] == 1

    state["fail"] = False
    recovered = supervisor.tick()
    assert recovered["phase"] == PHASE_COMPLETED
    assert recovered["consecutive_failures"] == 0


def test_supervisor_blocks_when_identity_ambiguous(tmp_path: Path) -> None:
    def reader(path: Path):
        return []

    supervisor = _supervisor(tmp_path, reader, identity_status=AMBIGUOUS)
    status = supervisor.tick()
    assert status["phase"] == PHASE_IDENTITY_CONFLICT


def test_diff_fingerprints_reports_added_and_removed_contracts() -> None:
    previous = {"1": ["a", "b"], "2": ["c"]}
    current = {"1": ["b", "d"], "3": ["e"]}
    diff = diff_chain_fingerprints(previous, current)
    assert diff.added_players == ("3",)
    assert diff.new_contracts == 2
    # 完全消失的球员单独计入 absent_players，不重复计为“合同被删除”。
    assert diff.removed_contracts == 1
    assert diff.absent_players == ("2",)
    assert chain_fingerprints([]) == {}


# --------------------------------------------------------------------------- AI 学习安全


def test_club_profiles_only_learn_from_verifiable_events_and_never_infer_fees() -> None:
    events = []
    for index in range(25):
        events.append(
            {
                "event_type": "CONTRACT_RENEWED" if index % 5 == 0 else "CONTRACT_STARTED",
                "player_uid": f"p{index}",
                "to_club_uid": "10",
                "to_club_name": "Club",
                "from_club_uid": "20",
                "contract_start": date(2024, 7, 1),
                "contract_end": date(2028, 6, 30),
                "wage": 10_000.0,
                "verification_status": "PARTIALLY_VERIFIED",
            }
        )
    events.append(
        {
            "event_type": "CONTRACT_STARTED",
            "player_uid": "bad",
            "to_club_uid": "10",
            "verification_status": "NOT_VERIFIED",
        }
    )
    profiles = build_club_profiles(events, player_birth_dates={"p1": date(2000, 1, 1)})
    profile = profiles["10"]
    assert profile.events_considered == 25
    assert profile.events_excluded == 1
    assert profile.renewal_rate == 0.2
    assert profile.areas["contract_length"] == DERIVED
    assert profile.areas["transfer_fee"] == "NOT_INFERRED"
    payload = profile.to_dict()
    assert "transfer_fee" not in payload
    assert payload["layer_legend"]["preference_statement"] == INFERRED

    # 小样本不给比率，也不做偏好推断。
    small = build_club_profiles(events[:3])["10"]
    assert small.renewal_rate is None
    assert small.areas["renewal_preference"] == "UNKNOWN"

    try:
        assert_not_fact_layer(DERIVED)
    except ValueError as exc:
        assert "不得写入真实事实库" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("推断层必须被事实库守卫拒绝")
