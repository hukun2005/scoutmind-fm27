"""FM27 只读导航配方（实验性，需实机坐标校准）。

导航只做“打开菜单 / 切换页面 / 翻页 / 选择赛季”。坐标以窗口尺寸比例表示，
不同分辨率只需替换 ``NavigationCoordinates``。

**安全**：每一步都经过 :class:`SafetyGate`；如果前台不是游戏窗口，直接放弃操作，
不抢占用户输入；遇到未知界面返回 ``False`` 而不是盲点。
"""

from __future__ import annotations

import ctypes
import time
from dataclasses import dataclass

from .capture import GameWindow, find_game_window, foreground_is_game, setup_dpi_awareness
from .safety import Action, SafetyGate

IS_WINDOWS = __import__("os").name == "nt"
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_VIRTUALDESK = 0x4000


@dataclass(frozen=True)
class NavigationCoordinates:
    """比例坐标（0~1），基于 2560x1600、中文界面的实测位置。"""

    recruitment_tab: tuple[float, float] = (0.224, 0.026)
    transfer_submenu: tuple[float, float] = (0.328, 0.065)
    transfer_history_item: tuple[float, float] = (0.350, 0.158)
    season_prev: tuple[float, float] = (0.566, 0.056)
    season_next: tuple[float, float] = (0.664, 0.056)
    next_page: tuple[float, float] | None = None
    prev_page: tuple[float, float] | None = None


class Fm27Navigator:
    def __init__(
        self,
        coordinates: NavigationCoordinates | None = None,
        *,
        safety: SafetyGate | None = None,
        settle_seconds: float = 0.9,
    ) -> None:
        self.coordinates = coordinates or NavigationCoordinates()
        self.safety = safety or SafetyGate()
        self.settle_seconds = settle_seconds
        setup_dpi_awareness()

    # ------------------------------------------------------------------ 基础
    def _click_fraction(self, window: GameWindow, point: tuple[float, float], action: Action) -> bool:
        self.safety.require(action)
        if not IS_WINDOWS:
            return False
        if not foreground_is_game(window):
            # 不抢焦点：只有游戏已经在前台时才执行导航。
            return False
        x = int(window.left + window.width * point[0])
        y = int(window.top + window.height * point[1])
        self._move_click(x, y)
        time.sleep(self.settle_seconds)
        return True

    @staticmethod
    def _move_click(x: int, y: int) -> None:
        user32 = ctypes.windll.user32
        width = user32.GetSystemMetrics(0)
        height = user32.GetSystemMetrics(1)
        ax = int(x * 65535 / max(width - 1, 1))
        ay = int(y * 65535 / max(height - 1, 1))
        user32.mouse_event(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, ax, ay, 0, 0)
        time.sleep(0.12)
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.06)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)

    # ------------------------------------------------------------------ 导航
    def open_transfer_history(self, window: GameWindow | None = None) -> bool:
        target = window or find_game_window()
        if target is None:
            return False
        if not self._click_fraction(target, self.coordinates.recruitment_tab, Action.OPEN_MENU):
            return False
        if not self._click_fraction(target, self.coordinates.transfer_submenu, Action.OPEN_MENU):
            return False
        return self._click_fraction(
            target, self.coordinates.transfer_history_item, Action.OPEN_TRANSFER_HISTORY
        )

    def select_previous_season(self, window: GameWindow | None = None) -> bool:
        target = window or find_game_window()
        return bool(target) and self._click_fraction(target, self.coordinates.season_prev, Action.SELECT_SEASON)

    def select_next_season(self, window: GameWindow | None = None) -> bool:
        target = window or find_game_window()
        return bool(target) and self._click_fraction(target, self.coordinates.season_next, Action.SELECT_SEASON)

    def next_page(self, window: GameWindow | None = None) -> bool:
        if self.coordinates.next_page is None:
            return False
        target = window or find_game_window()
        return bool(target) and self._click_fraction(target, self.coordinates.next_page, Action.NEXT_PAGE)

    # ------------------------------------------------------------------ OCR 闭环导航
    def open_transfer_history_guided(self, *, ocr, window: GameWindow | None = None, attempts: int = 3) -> bool:
        """用 OCR 动态定位菜单项，逐步打开“招募 → 转会 → 转会历史”。

        与固定坐标相比，这种方式能在分辨率/主题变化时自适应；每一步失败都会关闭
        菜单并重试，而不是盲点。
        """

        from .capture import capture_window
        from .page_detector import detect_page
        from .models import PageType

        target = window or find_game_window()
        if target is None:
            return False

        for _ in range(attempts):
            if not self._ensure_foreground(target):
                return False
            lines = ocr.recognize(capture_window(target))
            if detect_page(lines).page_type is PageType.TRANSFER_HISTORY:
                return True

            # 步骤 1：顶部导航“招募”；如果下拉已经打开则不要再点（会把它关掉）。
            already_open = (
                _find_line(lines, ("球员数据库",), y_min=65, y_max=145, x_min=520, x_max=900) is not None
            )
            if not already_open:
                self._click_at(target, 0.236, 0.026, Action.OPEN_MENU)
                time.sleep(self.settle_seconds)
                menu_lines = ocr.recognize(capture_window(target))
            else:
                menu_lines = lines

            # 步骤 2：招募下拉菜单是纵向列表，“转会”在第 6 项。
            summary = _find_line(menu_lines, ("概要",), y_min=65, y_max=130, x_min=520, x_max=860)
            if summary is None:
                self._press_escape()
                continue
            spacing = self._menu_spacing(menu_lines, summary)
            clicked = False
            for offset in (0, -1, 1, -2, 2):
                y_fraction = (summary.cy + (5 + offset) * spacing) / target.height
                self._click_at(target, 0.254, y_fraction, Action.OPEN_MENU)
                time.sleep(self.settle_seconds)
                submenu = ocr.recognize(capture_window(target))
                if _find_line(submenu, ("转会历史",), y_min=140):
                    clicked = True
                    break
            if not clicked:
                self._press_escape()
                continue

            # 步骤 3：下拉子菜单里的“转会历史”
            submenu = ocr.recognize(capture_window(target))
            history = _find_line(submenu, ("转会历史",), y_min=140)
            self._click_line(target, history, Action.OPEN_TRANSFER_HISTORY)
            time.sleep(self.settle_seconds)

            final_lines = ocr.recognize(capture_window(target))
            if detect_page(final_lines).page_type is PageType.TRANSFER_HISTORY:
                return True
            self._press_escape()

        return False

    @staticmethod
    def _menu_spacing(lines, summary) -> float:
        """用“概要”和“候选名单”的实际 y 计算菜单项间距。"""

        candidate = _find_line(lines, ("候选名单",), y_min=200, x_min=520, x_max=860)
        if candidate is not None and candidate.cy > summary.cy:
            return (candidate.cy - summary.cy) / 6.0
        return 46.0

    def _click_at(self, window: GameWindow, x_fraction: float, y_fraction: float, action: Action) -> None:
        self.safety.require(action)
        if not IS_WINDOWS:
            return
        self._move_click(
            int(window.left + window.width * x_fraction),
            int(window.top + window.height * y_fraction),
        )

    def _ensure_foreground(self, window: GameWindow) -> bool:
        from .capture import focus_game_window

        return focus_game_window(window)

    def _click_line(self, window: GameWindow, line, action: Action) -> None:
        self.safety.require(action)
        if not IS_WINDOWS:
            return
        x = int(window.left + line.cx)
        y = int(window.top + line.cy)
        self._move_click(x, y)

    @staticmethod
    def _press_escape() -> None:
        if not IS_WINDOWS:
            return
        user32 = ctypes.windll.user32
        user32.keybd_event(0x1B, 0, 0, 0)
        time.sleep(0.08)
        user32.keybd_event(0x1B, 0, 2, 0)
        time.sleep(0.4)


def _find_line(
    lines,
    tokens: tuple[str, ...],
    *,
    y_min: int | None = None,
    y_max: int | None = None,
    x_min: int | None = None,
    x_max: int | None = None,
    exclude: tuple[str, ...] = (),
):
    from .page_detector import compact

    for line in lines:
        text = compact(line.text)
        if not text:
            continue
        if y_min is not None and line.cy < y_min:
            continue
        if y_max is not None and line.cy > y_max:
            continue
        if x_min is not None and line.cx < x_min:
            continue
        if x_max is not None and line.cx > x_max:
            continue
        if any(token in text for token in tokens) and not any(bad in text for bad in exclude):
            return line
    return None


__all__ = ["Fm27Navigator", "NavigationCoordinates", "_find_line"]
