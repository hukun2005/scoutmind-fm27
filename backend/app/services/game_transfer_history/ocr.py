"""OCR 引擎抽象：Windows 内置 OCR（离线）与模拟引擎（测试用）。

FM27 使用 Unity 自绘界面，UI Automation 只能拿到一个空 ``Pane``，因此文本必须
来自截图 + OCR。这里只负责“图片 → 文本行 + 包围盒”，页面识别与解析在别处。
"""

from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path
from typing import Any, Iterable, Protocol

from .models import OcrLine


class OcrEngine(Protocol):
    name: str

    def recognize(self, image: Any) -> list[OcrLine]:  # pragma: no cover - protocol
        ...


def _run_async(coro):
    """在同步代码里执行 winrt 协程；若当前线程已有事件循环则转到新线程。"""

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    outcome: dict[str, Any] = {}

    def _target() -> None:
        try:
            outcome["value"] = asyncio.run(coro)
        except Exception as exc:  # noqa: BLE001 - 向上抛出真实异常
            outcome["error"] = exc

    thread = threading.Thread(target=_target)
    thread.start()
    thread.join()
    if "error" in outcome:
        raise outcome["error"]
    return outcome["value"]


def _bitmap_from_pil(image: Any):
    from winrt.windows.graphics.imaging import (
        BitmapAlphaMode,
        BitmapPixelFormat,
        SoftwareBitmap,
    )
    from winrt.windows.storage.streams import DataWriter

    rgba = image.convert("RGBA")
    width, height = rgba.size
    r, g, b, a = rgba.split()
    # Windows OCR 需要 BGRA8。
    from PIL import Image

    bgra = Image.merge("RGBA", (b, g, r, a)).tobytes()
    writer = DataWriter()
    writer.write_bytes(bgra)
    buffer = writer.detach_buffer()
    return SoftwareBitmap.create_copy_from_buffer(
        buffer, BitmapPixelFormat.BGRA8, width, height, BitmapAlphaMode.PREMULTIPLIED
    )


class WindowsOcrEngine:
    """使用 ``Windows.Media.Ocr``，离线、无外部二进制依赖。"""

    name = "windows-ocr"

    def __init__(self, language: str = "zh-Hans-CN") -> None:
        self.language = language
        self._engine = None

    @staticmethod
    def is_available() -> bool:
        try:
            import winrt.windows.media.ocr  # noqa: F401
        except Exception:
            return False
        return True

    def _build_engine(self):
        if self._engine is not None:
            return self._engine
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine as WinOcr

        engine = WinOcr.try_create_from_language(Language(self.language))
        if engine is None:
            engine = WinOcr.try_create_from_user_profile_languages()
        if engine is None:
            raise RuntimeError("系统未安装可用的 OCR 语言包")
        self._engine = engine
        return engine

    async def _recognize_async(self, bitmap) -> list[OcrLine]:
        engine = self._build_engine()
        result = await engine.recognize_async(bitmap)
        lines: list[OcrLine] = []
        for line in result.lines:
            words = list(line.words)
            if not words:
                continue
            x0 = min(word.bounding_rect.x for word in words)
            y0 = min(word.bounding_rect.y for word in words)
            x1 = max(word.bounding_rect.x + word.bounding_rect.width for word in words)
            y1 = max(word.bounding_rect.y + word.bounding_rect.height for word in words)
            text = "".join(word.text for word in words)
            lines.append(
                OcrLine(text=text.strip(), x=int(x0), y=int(y0), width=int(x1 - x0), height=int(y1 - y0))
            )
        return lines

    def recognize(self, image: Any) -> list[OcrLine]:
        bitmap = _bitmap_from_pil(image)
        return _run_async(self._recognize_async(bitmap))


class SimulatedOcrEngine:
    """从 JSON/内存读取固定 OCR 行；所有结果必须标记 SIMULATED。"""

    name = "simulated-ocr"

    def __init__(self, lines: Iterable[OcrLine] | Iterable[dict[str, Any]]) -> None:
        self._frames: list[list[OcrLine]] = []
        self._index = 0
        frame: list[OcrLine] = []
        for item in lines:
            if isinstance(item, OcrLine):
                frame.append(item)
            elif isinstance(item, dict) and "__page__" in item:
                self._frames.append(frame)
                frame = []
            elif isinstance(item, dict):
                frame.append(
                    OcrLine(
                        text=str(item.get("text", "")),
                        x=int(item.get("x", 0)),
                        y=int(item.get("y", 0)),
                        width=int(item.get("w", item.get("width", 0))),
                        height=int(item.get("h", item.get("height", 0))),
                    )
                )
        self._frames.append(frame)

    @classmethod
    def from_json(cls, path: str | Path) -> "SimulatedOcrEngine":
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        frames = payload.get("frames") if isinstance(payload, dict) else payload
        engine = cls([])
        engine._frames = [
            [
                OcrLine(
                    text=str(line.get("text", "")),
                    x=int(line.get("x", 0)),
                    y=int(line.get("y", 0)),
                    width=int(line.get("w", line.get("width", 0))),
                    height=int(line.get("h", line.get("height", 0))),
                )
                for line in frame
            ]
            for frame in frames
        ]
        return engine

    def recognize(self, image: Any = None) -> list[OcrLine]:
        if not self._frames:
            return []
        frame = self._frames[min(self._index, len(self._frames) - 1)]
        self._index += 1
        return list(frame)


def dedupe_lines(lines: Iterable[OcrLine]) -> list[OcrLine]:
    """OCR 偶尔重复输出同一行，按内容 + 位置去重。"""

    seen: set[tuple[str, int, int]] = set()
    result: list[OcrLine] = []
    for line in lines:
        key = (line.text, line.x // 4, line.y // 4)
        if key in seen:
            continue
        seen.add(key)
        result.append(line)
    return result


def lines_to_text(lines: Iterable[OcrLine]) -> str:
    return "\n".join(line.text for line in lines)


__all__ = [
    "OcrEngine",
    "WindowsOcrEngine",
    "SimulatedOcrEngine",
    "dedupe_lines",
    "lines_to_text",
]
