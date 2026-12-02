"""只读安全护栏。

游戏 UI 自动化只允许“读取页面 + 导航”。任何会改变游戏状态的动作（报价、签约、
出售、确认交易、提交谈判、修改阵容、保存存档）都在白名单之外，遇到即停止。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Action(str, Enum):
    # 只读 / 导航
    CAPTURE = "capture"
    OPEN_MENU = "open_menu"
    OPEN_TRANSFER_HISTORY = "open_transfer_history"
    NEXT_PAGE = "next_page"
    PREV_PAGE = "prev_page"
    SELECT_SEASON = "select_season"
    SCROLL = "scroll"
    # 禁止
    BID = "bid"
    SIGN = "sign"
    SELL = "sell"
    TERMINATE_CONTRACT = "terminate_contract"
    CONFIRM_TRANSFER = "confirm_transfer"
    SUBMIT_NEGOTIATION = "submit_negotiation"
    CHANGE_SQUAD = "change_squad"
    SAVE_GAME = "save_game"
    UNKNOWN = "unknown"


READ_ONLY_ACTIONS = frozenset(
    {
        Action.CAPTURE,
        Action.OPEN_MENU,
        Action.OPEN_TRANSFER_HISTORY,
        Action.NEXT_PAGE,
        Action.PREV_PAGE,
        Action.SELECT_SEASON,
        Action.SCROLL,
    }
)


class SafetyViolation(RuntimeError):
    """尝试执行非只读动作。"""


@dataclass
class SafetyGate:
    """记录被拒绝的动作，便于报告“未知界面已停止导航”。"""

    violations: list[dict[str, str]] = field(default_factory=list)

    def allow(self, action: Action) -> bool:
        return action in READ_ONLY_ACTIONS

    def require(self, action: Action) -> None:
        if not self.allow(action):
            self.violations.append({"action": action.value, "reason": "非只读动作被安全护栏拒绝"})
            raise SafetyViolation(f"动作 {action.value} 不在只读白名单内")

    def record_unknown_ui(self, detail: str) -> None:
        self.violations.append({"action": "unknown_ui", "reason": detail})


__all__ = ["Action", "READ_ONLY_ACTIONS", "SafetyGate", "SafetyViolation"]
