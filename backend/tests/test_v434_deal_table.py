"""V4.3.4 Phase 4：Deal Table → agreed 交易映射与隔离测试。

上游 Reader 只把 Deal Table 中 ``0x13``（已达成未执行）导出为 ``agreed_transfer``；
``0x14``/``0x0F`` 不导出。这里在协议/导入层验证 ScoutMind 的处理口径：

* 0x13 → ``Transfer.status='agreed'``，不进入 completed，不产生金额；
* 未来日期保留为该协议日期，过去日期不被自动升级为 completed；
* 重复扫描幂等；缺金额保持 NULL；缺俱乐部保留未知；
* 存档隔离；同名不同 UID 不合并；同一球员多个已达成目标全部保留并标记冲突。
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select

from app.analytics.deals import category_of
from app.ingestion.importer import ScanImporter
from app.ingestion.protocol import ScanPayload
from app.models import FmSave, PlayerInstance, Transfer

from tests.helpers import club_row, player_row, scan_document


def _player_with_agreed(uid: str, name: str, to_club: str, when: str | None, **kwargs) -> dict:
    row = player_row(uid, name, **kwargs)
    agreed = {"to_club_uid": to_club}
    if when is not None:
        agreed["transfer_date"] = when
    row["agreed_transfer"] = agreed
    return row


def _import(db, save: FmSave, scan_id: str, when: datetime, players: list[dict], clubs: list[dict] | None = None):
    document = scan_document(scan_id=scan_id, when=when, players=players, clubs=clubs)
    return ScanImporter(db).import_payload(save.id, ScanPayload.model_validate(document))


def _transfers(db, save: FmSave) -> list[Transfer]:
    return list(db.scalars(select(Transfer).where(Transfer.fm_save_id == save.id).order_by(Transfer.id)))


def test_agreed_transfer_imports_as_agreed_not_completed(db, save) -> None:
    outcome = _import(
        db,
        save,
        "deal-1",
        datetime(2027, 6, 1, 9, tzinfo=timezone.utc),
        [_player_with_agreed("U1", "Deal Player", "C2", "2027-07-01")],
    )
    db.commit()
    assert outcome.pending_transfers_created == 1

    transfer = _transfers(db, save)[0]
    assert transfer.status == "agreed"
    assert transfer.transfer_date.isoformat() == "2027-07-01"
    assert category_of(transfer) == "agreed"
    # 上游金额不可靠且未导出：所有金额字段必须保持 NULL，不能补 0。
    assert transfer.base_fee is None
    assert transfer.fee_paid is None
    assert transfer.effective_fee is None
    assert transfer.to_club_name == "Kingsport City"


def test_past_effective_date_is_not_promoted_to_completed(db, save) -> None:
    """生效日期已过但 Reader 仍报 agreed：不猜已完成，保留 agreed 与原始日期。"""
    _import(
        db,
        save,
        "deal-past",
        datetime(2027, 8, 1, 9, tzinfo=timezone.utc),
        [_player_with_agreed("U2", "Past Deal", "C2", "2027-07-01")],
    )
    db.commit()
    transfer = _transfers(db, save)[0]
    assert transfer.status == "agreed"
    assert transfer.status != "completed"
    assert transfer.transfer_date.isoformat() == "2027-07-01"
    assert transfer.effective_fee is None


def test_agreed_transfer_is_idempotent_across_scans(db, save) -> None:
    first = _import(
        db,
        save,
        "deal-a",
        datetime(2027, 6, 1, 9, tzinfo=timezone.utc),
        [_player_with_agreed("U3", "Stable Deal", "C2", "2027-07-01")],
    )
    second = _import(
        db,
        save,
        "deal-b",
        datetime(2027, 6, 2, 9, tzinfo=timezone.utc),
        [_player_with_agreed("U3", "Stable Deal", "C2", "2027-07-01")],
    )
    db.commit()
    assert first.pending_transfers_created == 1
    assert second.pending_transfers_created == 0
    assert len(_transfers(db, save)) == 1


def test_agreed_transfer_with_unknown_club_keeps_unknown(db, save) -> None:
    _import(
        db,
        save,
        "deal-club",
        datetime(2027, 6, 1, 9, tzinfo=timezone.utc),
        [_player_with_agreed("U4", "No Club Deal", "C9", "2027-07-01")],
    )
    db.commit()
    transfer = _transfers(db, save)[0]
    assert transfer.to_club_id is None
    assert transfer.to_club_name == "C9", "缺失俱乐部保留原始 uid，不猜测名称"


def test_agreed_transfer_is_isolated_between_saves(db, save) -> None:
    other = FmSave(user_id=save.user_id, name="另一个存档", game_version="27.0", game_build="test", is_active=False)
    db.add(other)
    db.commit()

    _import(db, save, "deal-iso-a", datetime(2027, 6, 1, 9, tzinfo=timezone.utc), [_player_with_agreed("U5", "Iso Deal", "C2", "2027-07-01")])
    second = _import(db, other, "deal-iso-b", datetime(2027, 6, 1, 9, tzinfo=timezone.utc), [_player_with_agreed("U5", "Iso Deal", "C2", "2027-07-01")])
    db.commit()

    # 另一个存档不能因为 record_id 相同就跳过导入。
    assert second.pending_transfers_created == 1
    assert len(_transfers(db, save)) == 1
    assert len(_transfers(db, other)) == 1
    assert db.scalar(select(func.count()).select_from(PlayerInstance)) == 2


def test_same_name_players_are_not_merged(db, save) -> None:
    clubs = [club_row("C1", "Northbridge United", user_club=True), club_row("C2", "Kingsport City"), club_row("C3", "Riverside FC")]
    _import(
        db,
        save,
        "deal-name",
        datetime(2027, 6, 1, 9, tzinfo=timezone.utc),
        [
            _player_with_agreed("N1", "Same Name", "C2", "2027-07-01"),
            _player_with_agreed("N2", "Same Name", "C3", "2027-07-01"),
        ],
        clubs=clubs,
    )
    db.commit()
    instances = list(db.scalars(select(PlayerInstance).where(PlayerInstance.fm_save_id == save.id)))
    assert len(instances) == 2, "同一姓名不同 UID 必须是两个实例"
    targets = sorted(transfer.to_club_name for transfer in _transfers(db, save))
    assert targets == ["Kingsport City", "Riverside FC"]


def test_second_agreed_target_keeps_both_and_flags_conflict(db, save) -> None:
    clubs = [club_row("C1", "Northbridge United", user_club=True), club_row("C2", "Kingsport City"), club_row("C3", "Riverside FC")]
    _import(
        db,
        save,
        "deal-c1",
        datetime(2027, 6, 1, 9, tzinfo=timezone.utc),
        [_player_with_agreed("K1", "Conflicted Deal", "C2", "2027-07-01")],
        clubs=clubs,
    )
    second = _import(
        db,
        save,
        "deal-c2",
        datetime(2027, 6, 2, 9, tzinfo=timezone.utc),
        [_player_with_agreed("K1", "Conflicted Deal", "C3", "2027-08-01")],
        clubs=clubs,
    )
    db.commit()

    rows = _transfers(db, save)
    assert len(rows) == 2, "两条已达成目标都必须保留，不能静默覆盖"
    assert {row.to_club_name for row in rows} == {"Kingsport City", "Riverside FC"}
    assert any("多条已达成" in warning for warning in second.warnings)
    assert all(row.status == "agreed" for row in rows)
