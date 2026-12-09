"""官方中文球员名（离线、只读）。

数据来源：FM27 安装目录的 ``lang_db.dat``、游戏在对局中生成的比赛/球探录制文件
（``.rec`` / ``.pkm`` / ``.scm`` / ``.apm``）以及存档 ``.fm`` 中的姓名渲染缓存。
所有译名均由游戏自身产生，未做任何人工推断；无法可靠确定的姓名返回 ``None``，
调用方应继续显示英文原名。

构建脚本：``tools/build_player_names_zh.py``。
"""

from __future__ import annotations

import gzip
import json
import threading
import unicodedata
from pathlib import Path

_DICTIONARY_PATH = Path(__file__).with_name("data") / "player_names_zh.json.gz"
_MAX_SURNAME_TOKENS = 4


def normalize_name(value: str) -> str:
    """与构建脚本一致的大小写/重音归一化。"""
    text = unicodedata.normalize("NFKD", value)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(text.lower().split())


class PlayerNameDictionary:
    """精确全名表 + 名/姓词条表。"""

    __slots__ = ("exact", "shared", "first", "last")

    def __init__(self, payload: dict[str, dict[str, str]]) -> None:
        self.exact: dict[str, str] = payload.get("exact", {})
        self.shared: dict[str, str] = payload.get("shared", {})
        self.first: dict[str, str] = payload.get("first", {})
        self.last: dict[str, str] = payload.get("last", {})

    def resolve_detail(self, full_name: str | None) -> tuple[str, str] | None:
        """返回 ``(中文名, 来源)``；无法可靠确定时返回 ``None``。

        来源只有两种，均为游戏自身数据：整名渲染缓存（``fm27_render_cache``）与
        官方词表名/姓组合（``fm27_lang_db_components``）。不存在机器翻译结果。
        """
        if not full_name:
            return None
        key = normalize_name(full_name)
        if not key:
            return None
        exact = self.exact.get(key)
        if exact:
            return exact, "fm27_render_cache"
        tokens = key.split()
        if len(tokens) == 1:
            # 单名球员（Hulk、Paulinho 等）直接查词条。
            single = self._lookup_component(tokens[0])
            return (single, "fm27_lang_db_components") if single else None
        first = self.first.get(tokens[0]) or self.shared.get(tokens[0])
        last = None
        # 姓氏可能由多个词组成（de Jong、van Dijk、van den Berg），优先匹配最长后缀。
        for size in range(min(_MAX_SURNAME_TOKENS, len(tokens) - 1), 0, -1):
            suffix = " ".join(tokens[-size:])
            candidate = self.last.get(suffix) or self.shared.get(suffix)
            if candidate:
                last = candidate
                break
        if first and last:
            return f"{first}·{last}", "fm27_lang_db_components"
        return None

    def _lookup_component(self, token: str) -> str | None:
        return self.first.get(token) or self.last.get(token) or self.shared.get(token)

    def resolve(self, full_name: str | None) -> str | None:
        """返回官方中文名；无法可靠确定时返回 ``None``。"""
        detail = self.resolve_detail(full_name)
        return detail[0] if detail else None

    def matches(self, full_name: str | None, query: str) -> bool:
        """中文查询匹配：全名/任一部分包含查询串。"""
        localized = self.resolve(full_name)
        return bool(localized and query in localized)


_dictionary: PlayerNameDictionary | None = None
_user_payload: dict[str, object] | None = None
_dictionary_lock = threading.Lock()


def set_user_dictionary(payload: dict[str, object] | None) -> None:
    """注册由玩家安装目录 ``lang_db.dat`` 解析出的词条表（优先于内置词典）。

    只覆盖 ``shared`` / ``first`` / ``last`` 三张词条表；``exact`` 仍来自内置词典
    中游戏实际渲染过的整名缓存，避免用语言库里的随机人全名覆盖真实球员。
    """
    global _user_payload, _dictionary
    with _dictionary_lock:
        _user_payload = payload
        _dictionary = None


def _build_dictionary() -> PlayerNameDictionary:
    with gzip.open(_DICTIONARY_PATH, "rt", encoding="utf-8") as handle:
        payload = json.load(handle)
    if _user_payload:
        for key in ("shared", "first", "last"):
            merged = dict(payload.get(key) or {})
            merged.update(_user_payload.get(key) or {})  # type: ignore[arg-type]
            payload[key] = merged
    return PlayerNameDictionary(payload)


def dictionary() -> PlayerNameDictionary:
    """懒加载词典（内置约 2.6 MB 压缩；玩家语言库索引优先生效）。"""
    global _dictionary
    if _dictionary is None:
        with _dictionary_lock:
            if _dictionary is None:
                _dictionary = _build_dictionary()
    return _dictionary


def resolve_player_name_zh(full_name: str | None) -> str | None:
    """便捷函数：英文全名 → 官方中文名（或 ``None``）。"""
    return dictionary().resolve(full_name)


def resolve_player_name_info(full_name: str | None) -> dict[str, object]:
    """英文全名 → 名称元数据，供 API 暴露来源与验证状态。

    字段保持与任务书 §3.2 一致：``name_original`` / ``name_zh`` / ``name_language`` /
    ``name_source`` / ``name_verified``。缺失时中文名为 ``None``，绝不返回翻译猜测。
    """
    detail = dictionary().resolve_detail(full_name)
    return {
        "name_original": full_name,
        "name_zh": detail[0] if detail else None,
        "name_language": "zh-CN" if detail else None,
        "name_source": detail[1] if detail else None,
        "name_verified": bool(detail),
    }


def is_chinese_query(query: str) -> bool:
    """查询串是否包含中日韩统一表意文字。"""
    return any("\u3400" <= ch <= "\u9fff" for ch in query)


def describe_player_name(
    full_name: str | None,
    *,
    name_zh: str | None = None,
    name_source: str | None = None,
    name_status: str | None = None,
) -> dict[str, object]:
    """统一的姓名展示载荷：优先使用已落库的官方中文名，其次词典，最后回退原名。

    任何情况下都不会生成翻译；没有中文名时明确返回 ``name_zh=None`` 与对应状态。
    当读取器直接读到游戏内的中文姓名（``VERIFIED_CHINESE_NAME``）时，调用方把该姓名
    作为 ``name_zh`` 传入，这里不再重复推断。
    """
    detail = dictionary().resolve_detail(full_name)
    localized = (name_zh or "").strip() or (detail[0] if detail else None)
    if localized:
        return {
            "name_original": full_name,
            "name_zh": localized,
            "name_language": "zh-CN",
            "name_source": name_source or (detail[1] if detail else "game_memory_name"),
            "name_verified": True,
            "name_status": "VERIFIED_CHINESE_NAME",
        }

    status = name_status or ("VERIFIED_ORIGINAL_NAME" if full_name else "NAME_UNAVAILABLE")
    return {
        "name_original": full_name,
        "name_zh": None,
        "name_language": None,
        "name_source": name_source or (detail[1] if detail else None),
        "name_verified": status in {"VERIFIED_GAME_NAME", "VERIFIED_ORIGINAL_NAME"} and bool(full_name),
        "name_status": status,
    }
