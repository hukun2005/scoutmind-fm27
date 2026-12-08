"""V6.6.2：从玩家安装目录的 lang_db.dat 构建中文名索引。"""

from __future__ import annotations

import zstandard as zstd

from app.localization import lang_db, player_name_zh

MARKER = b"\xff\xff\xff\xff"
HEADER = b"\x00" * 38


def _group(zh: str, *english: str, key: int = 7) -> bytes:
    """构造一条语言库姓名词组记录（与游戏文件同构）。"""
    zh_bytes = zh.encode("utf-8")
    body = bytes([key]) + b"\x00\x00" + len(zh_bytes).to_bytes(4, "little") + zh_bytes
    body += b"\x00\x00\x00\x00"
    for entry in english:
        raw = entry.encode("utf-8")
        body += len(raw).to_bytes(4, "little") + raw + b"\x00\x00\x00\x00"
    return MARKER + body


def _raw(*groups: bytes) -> bytes:
    return b"".join(groups)


def _lang_db_bytes(*groups: bytes) -> bytes:
    return HEADER + zstd.ZstdCompressor().compress(_raw(*groups))


def _write_lang_db(tmp_path, *groups: bytes):
    version = "2700"
    folder = tmp_path / "db" / version / f"{version}_fm"
    folder.mkdir(parents=True)
    path = folder / "lang_db.dat"
    path.write_bytes(_lang_db_bytes(*groups))
    return path


def test_parse_components_keeps_single_name_entries():
    data = _raw(
        _group("哈里", "Harry"),
        _group("凯恩", "Kane"),
        _group("胡尔克", "Hulk"),
        _group("德容", "de Jong"),
    )
    components = lang_db.parse_components(data)
    assert components["harry"].most_common(1)[0][0] == "哈里"
    assert components["kane"].most_common(1)[0][0] == "凯恩"
    assert components["hulk"].most_common(1)[0][0] == "胡尔克"
    assert components["de jong"].most_common(1)[0][0] == "德容"


def test_majority_variant_is_used_and_ties_are_dropped():
    data = _raw(
        _group("凯恩", "Kane", key=1),
        _group("凯恩", "Kane", key=2),
        _group("卡内", "Kane", key=3),
        _group("阿里", "Harry", key=4),
        _group("哈利", "Harry", key=5),
    )
    payload = lang_db.build_payload(__import__("pathlib").Path("x"), data, "sha")
    assert payload["shared"]["kane"] == "凯恩"
    assert "harry" not in payload["shared"]  # 1:1 并列，无法确定


def test_ensure_dictionary_builds_cache_and_registers(tmp_path, monkeypatch):
    version = "2700"
    _write_lang_db(
        tmp_path,
        _group("哈里", "Harry"),
        _group("凯恩", "Kane"),
        _group("罗伯特", "Robert"),
        _group("莱万多夫斯基", "Lewandowski"),
        _group("德容", "de Jong"),
        _group("卢克", "Luuk"),
    )
    data_dir = tmp_path / "appdata"
    monkeypatch.setattr(lang_db.settings, "data_dir", data_dir)

    result = lang_db.ensure_dictionary(str(tmp_path / "db"), version)
    assert result["valid"] is True
    assert result["shared"] >= 5
    assert (data_dir / "fm_name_patch" / "lang_db_dictionary.json.gz").is_file()

    assert player_name_zh.resolve_player_name_zh("Harry Kane") == "哈里·凯恩"
    assert player_name_zh.resolve_player_name_zh("Luuk de Jong") == "卢克·德容"

    # 第二次调用命中缓存，不再重新解析。
    again = lang_db.ensure_dictionary(str(tmp_path / "db"), version)
    assert again["built_at"] == result["built_at"]

    # 恢复全局词典，避免影响其他用例。
    player_name_zh.set_user_dictionary(None)


def test_missing_lang_db_reports_error(tmp_path, monkeypatch):
    monkeypatch.setattr(lang_db.settings, "data_dir", tmp_path / "appdata")
    result = lang_db.ensure_dictionary(str(tmp_path / "db"), "2700")
    assert result["valid"] is False
    assert result["error"]


def test_user_dictionary_overrides_bundled_components():
    player_name_zh.set_user_dictionary({"shared": {"harry": "哈里", "kane": "凯恩"}})
    try:
        assert player_name_zh.resolve_player_name_zh("Harry Kane") == "哈里·凯恩"
    finally:
        player_name_zh.set_user_dictionary(None)


def test_single_name_and_multiword_surname_resolution():
    player_name_zh.set_user_dictionary(
        {"shared": {"hulk": "胡尔克", "luuk": "卢克", "de jong": "德容"}}
    )
    try:
        assert player_name_zh.resolve_player_name_zh("Hulk") == "胡尔克"
        assert player_name_zh.resolve_player_name_zh("Luuk de Jong") == "卢克·德容"
        assert player_name_zh.resolve_player_name_zh("Zzyzx Quorvath") is None
    finally:
        player_name_zh.set_user_dictionary(None)


def test_recruitment_payload_carries_chinese_name():
    """招募推荐列表与阵容/详情页一样返回 name_zh。"""
    from types import SimpleNamespace

    from app.analytics.recruitment import _player_payload

    player_name_zh.set_user_dictionary({"shared": {"harry": "哈里", "kane": "凯恩"}})
    try:
        item = SimpleNamespace(
            instance_id=1,
            player_id=2,
            name="Harry Kane",
            age=33,
            position="ST",
            slot="ST",
            position_group="FW",
            ca=180,
            pa=190,
            market_value=None,
            wage=None,
            contract_end=None,
            club_id=3,
            club_name="拜仁慕尼黑足球俱乐部",
            club_league="德国足球甲级联赛",
            minutes_played=None,
            appearances=None,
        )
        payload = _player_payload(item)
        assert payload["name"] == "Harry Kane"
        assert payload["name_zh"] == "哈里·凯恩"
        assert payload["name_status"] == "VERIFIED_CHINESE_NAME"
    finally:
        player_name_zh.set_user_dictionary(None)
