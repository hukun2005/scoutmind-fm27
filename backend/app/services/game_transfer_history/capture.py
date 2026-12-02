"""游戏窗口发现、只读截图与用户操作检测（Windows）。

只做两件事：找到 FM27 窗口并截图；判断用户是否正在操作其他窗口。
**不做任何写操作**：不注入输入、不点击、不保存游戏。
"""

from __future__ import annotations

import ctypes
import hashlib
import os
import time
from ctypes import wintypes
from dataclasses import dataclass
from typing import Any

from .config import GAME_PROCESS_NAMES, GAME_WINDOW_TITLES

IS_WINDOWS = os.name == "nt"
PW_RENDERFULLCONTENT = 0x00000002


@dataclass
class GameWindow:
    hwnd: int
    title: str
    pid: int
    left: int
    top: int
    width: int
    height: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "hwnd": hex(self.hwnd),
            "title": self.title,
            "pid": self.pid,
            "left": self.left,
            "top": self.top,
            "width": self.width,
            "height": self.height,
        }


def setup_dpi_awareness() -> None:
    """让本进程按物理像素工作，避免截图与点击坐标错位。"""

    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def _process_name(pid: int) -> str | None:
    if not IS_WINDOWS:
        return None
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return buffer.value
    finally:
        kernel32.CloseHandle(handle)
    return None


def process_executable(pid: int) -> str | None:
    return _process_name(pid)


def _window_title(hwnd: int) -> str:
    length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buffer = ctypes.create_unicode_buffer(length + 1)
    ctypes.windll.user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def _window_pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def find_game_window() -> GameWindow | None:
    """枚举顶层窗口，返回匹配 FM27 的窗口。"""

    if not IS_WINDOWS:
        return None

    matches: list[GameWindow] = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _lparam):
        title = _window_title(hwnd)
        if not title:
            return True
        lowered = title.lower()
        if not any(anchor in lowered for anchor in GAME_WINDOW_TITLES):
            return True
        pid = _window_pid(hwnd)
        exe = (_process_name(pid) or "").lower()
        exe_name = os.path.basename(exe).rsplit(".", 1)[0]
        if exe_name and not any(name in exe_name for name in GAME_PROCESS_NAMES):
            # 标题匹配但进程名不符（例如浏览器标签页标题），跳过。
            if not exe_name.startswith("fm"):
                return True
        rect = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
        matches.append(
            GameWindow(
                hwnd=int(hwnd),
                title=title,
                pid=pid,
                left=rect.left,
                top=rect.top,
                width=rect.right - rect.left,
                height=rect.bottom - rect.top,
            )
        )
        return True

    ctypes.windll.user32.EnumWindows(WNDENUMPROC(callback), 0)
    if not matches:
        return None
    # 优先面积最大且处于显示状态的窗口。
    matches.sort(key=lambda item: item.width * item.height, reverse=True)
    return matches[0]


def is_game_running() -> bool:
    return find_game_window() is not None


def focus_game_window(window: GameWindow | None = None) -> bool:
    """把游戏窗口切到前台（仅供用户显式授权的实机采集使用）。"""

    if not IS_WINDOWS:
        return False
    target = window or find_game_window()
    if target is None:
        return False
    user32 = ctypes.windll.user32
    user32.ShowWindow(target.hwnd, 9)
    try:
        user32.SetForegroundWindow(target.hwnd)
    except Exception:
        return False
    time.sleep(0.6)
    return user32.GetForegroundWindow() == target.hwnd


def foreground_is_game(window: GameWindow | None = None) -> bool:
    if not IS_WINDOWS:
        return False
    target = window or find_game_window()
    if target is None:
        return False
    return ctypes.windll.user32.GetForegroundWindow() == target.hwnd


def user_activity_detected(window: GameWindow | None = None) -> bool:
    """用户切到其他窗口即视为“正在操作”，采集必须暂停。"""

    if not IS_WINDOWS:
        return False
    target = window or find_game_window()
    if target is None:
        return True
    return ctypes.windll.user32.GetForegroundWindow() != target.hwnd


def capture_window(window: GameWindow) -> Any:
    """用 ``PrintWindow`` 截图，不抢焦点、不改变窗口状态。"""

    if not IS_WINDOWS:
        raise RuntimeError("窗口截图仅支持 Windows")
    from PIL import Image

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    width, height = window.width, window.height
    if width <= 0 or height <= 0:
        raise RuntimeError("游戏窗口尺寸无效")

    hdc = user32.GetWindowDC(window.hwnd)
    if not hdc:
        raise RuntimeError("无法获取窗口 DC")
    memory_dc = gdi32.CreateCompatibleDC(hdc)
    bitmap = gdi32.CreateCompatibleBitmap(hdc, width, height)
    gdi32.SelectObject(memory_dc, bitmap)
    try:
        ok = user32.PrintWindow(window.hwnd, memory_dc, PW_RENDERFULLCONTENT)
        if not ok:
            raise RuntimeError("PrintWindow 调用失败")

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [
                ("biSize", wintypes.DWORD),
                ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD),
                ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG),
                ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD),
            ]

        header = BITMAPINFOHEADER()
        header.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        header.biWidth = width
        header.biHeight = -height
        header.biPlanes = 1
        header.biBitCount = 32
        header.biCompression = 0
        buffer = ctypes.create_string_buffer(width * height * 4)
        gdi32.GetDIBits(memory_dc, bitmap, 0, height, buffer, ctypes.byref(header), 0)
        image = Image.frombuffer("RGBA", (width, height), buffer, "raw", "BGRA", 0, 1).convert("RGB")
        return image
    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory_dc)
        user32.ReleaseDC(window.hwnd, hdc)


def screenshot_sha256(image: Any) -> str:
    """对解码后的像素做哈希，避免 PNG 编码差异导致同一画面哈希不同。"""

    if hasattr(image, "tobytes"):
        payload = image.tobytes()
    else:  # 已是 bytes
        payload = bytes(image)
    return hashlib.sha256(payload).hexdigest()


def save_screenshot(image: Any, path: str) -> str:
    from pathlib import Path

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    image.save(target)
    return str(target)


def wait_for_stable_window(timeout: float = 5.0) -> GameWindow | None:
    """等待游戏窗口尺寸稳定（启动/切换存档时会短暂重绘）。"""

    deadline = time.time() + timeout
    previous: tuple[int, int] | None = None
    while time.time() < deadline:
        window = find_game_window()
        if window is None:
            time.sleep(0.3)
            continue
        size = (window.width, window.height)
        if size == previous and size[0] > 0:
            return window
        previous = size
        time.sleep(0.3)
    return find_game_window()


__all__ = [
    "GameWindow",
    "capture_window",
    "find_game_window",
    "focus_game_window",
    "foreground_is_game",
    "is_game_running",
    "process_executable",
    "save_screenshot",
    "screenshot_sha256",
    "setup_dpi_awareness",
    "user_activity_detected",
    "wait_for_stable_window",
]
