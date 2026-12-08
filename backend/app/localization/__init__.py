"""官方中文名与本地化辅助。"""

from .player_name_zh import (
    describe_player_name,
    dictionary,
    is_chinese_query,
    normalize_name,
    resolve_player_name_info,
    resolve_player_name_zh,
    set_user_dictionary,
)

__all__ = [
    "describe_player_name",
    "dictionary",
    "is_chinese_query",
    "normalize_name",
    "resolve_player_name_info",
    "resolve_player_name_zh",
    "set_user_dictionary",
]
