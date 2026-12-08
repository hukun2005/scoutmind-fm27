"""V6.6：导入按报文绑定本队 + 爆棚 LNC 补丁真实解析（任务书 §3 / §6）。"""

from __future__ import annotations

from app.localization import fm_patch
from app.models import Club, FmSave
from tests.helpers import club_row, import_document, player_row, scan_document


def test_import_binds_user_club_from_scan_payload(db, save):
    """换队后的扫描报文 myClub 是绑定本队的证据，不能被旧指针挡住。"""
    stale = Club(fm_save_id=save.id, uid="OLD", name="Old Club")
    db.add(stale)
    db.flush()
    save.user_club_id = stale.id
    save.user_club_source = "auto"
    db.commit()

    document = scan_document(
        players=[player_row("P1", "New Club Player", club_uid="NEW1")],
        clubs=[club_row("NEW1", "新本队")],
    )
    document["scan"]["user_club_uid"] = "NEW1"
    import_document(db, document)

    db.refresh(save)
    club = db.query(Club).filter(Club.fm_save_id == save.id, Club.uid == "NEW1").one()
    assert save.user_club_id == club.id
    assert save.user_club_source == "payload_clubs"


def test_manual_user_club_is_never_overridden(db, save):
    manual = Club(fm_save_id=save.id, uid="MANUAL", name="Manual Club")
    db.add(manual)
    db.flush()
    save.user_club_id = manual.id
    save.user_club_source = "manual"
    db.commit()

    document = scan_document(players=[player_row("P1", "Player", club_uid="NEW1")], clubs=[club_row("NEW1", "新本队")])
    document["scan"]["user_club_uid"] = "NEW1"
    import_document(db, document)

    db.refresh(save)
    assert save.user_club_id == manual.id
    assert save.user_club_source == "manual"


def test_scan_base_currency_backfills_unknown_transfer_currency(db, save):
    """报文声明的基础货币只补缺失币种，金额与原始币种证据都保留。"""
    from app.models import Transfer
    from tests.helpers import transfer_row

    row = transfer_row("T1", "P1", "Currency Player", 3_300, club_from="C2", club_to="C1")
    row["currency"] = "UNKNOWN"
    document = scan_document(
        players=[player_row("P1", "Currency Player", club_uid="C1")],
        transfers=[row],
    )
    document["scan"]["base_currency"] = "GBP"
    import_document(db, document)

    transfer = db.query(Transfer).filter(Transfer.fm_save_id == save.id).one()
    assert transfer.currency == "GBP"
    assert transfer.currency_original == "UNKNOWN"
    assert float(transfer.base_fee) == 3_300.0


def _write_patch_tree(root):
    version = root / "shared" / "data" / "database" / "db" / "2700"
    lnc = version / "lnc" / "all"
    lnc.mkdir(parents=True)
    lines = [
        '"CLUB_LONG_NAME_CHANGE" \t602\t "阿森纳足球俱乐部" 1000002',
        '"CLUB_SHORT_NAME_CHANGE" \t602\t "阿森纳" 1000002',
        '"CHANGE_PLAYER_NAME"\t28122642\t "Bukayo" "布卡约·萨卡" "Saka"',
    ]
    (lnc / "clubs.lnc").write_bytes(b"\xff\xfe" + "\n".join(lines).encode("utf-16-le"))
    binary = version / "dbc" / "permanent"
    binary.mkdir(parents=True)
    (binary / "name.dbc").write_bytes(b"\x00\x01BINARY")
    return version


def test_scan_patch_parses_lnc_applies_club_name_and_reports_binary(db, save, monkeypatch, tmp_path):
    install = tmp_path / "FM27"
    _write_patch_tree(install)
    monkeypatch.setenv("SCOUTMIND_FM27_DIR", str(install))

    club = Club(fm_save_id=save.id, uid="602", name="Arsenal")
    db.add(club)
    db.commit()

    result = fm_patch.scan_patch(force=True)
    assert result.selected_version == "2700"
    assert result.club_names["602"] == "阿森纳足球俱乐部"
    assert result.club_short_names["602"] == "阿森纳"
    assert result.player_names["28122642"] == "布卡约·萨卡"
    failed = [item for item in result.files if not item.parsed]
    assert failed and failed[0].suffix == ".dbc"
    assert "二进制" in (failed[0].error or "")

    applied = fm_patch.apply_names(db, result)
    db.refresh(club)
    assert club.name_zh == "阿森纳足球俱乐部"
    assert applied["club_rows_updated"] >= 1

    cached = fm_patch.scan_patch()
    assert cached.used_cache is True
