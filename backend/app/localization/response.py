"""球员姓名本地化：为 JSON 响应补上官方中文名（V6.6.3）。

各业务接口历史上用 ``player_name`` 承载英文原名；中文名只在部分接口（球员列表、
阵容、招募）里返回。这里在 ASGI 响应层统一补齐：凡是 JSON 对象里带 ``player_name``
（或 ``full_name``）且没有 ``name_zh`` 的，用游戏语言库索引解析后追加 ``name_zh``，
原字段保持不变。解析失败、非 JSON、压缩响应或超大响应一律原样透传。
"""

from __future__ import annotations

import json
from typing import Any, Awaitable, Callable

from ..localization import resolve_player_name_zh

Send = Callable[[dict[str, Any]], Awaitable[None]]
_MAX_BYTES = 8 << 20
_NAME_KEYS = ("player_name", "player_name_original", "full_name")


def inject_player_names(payload: Any) -> bool:
    """递归为字典补 ``name_zh``；返回是否有改动。"""
    changed = False
    if isinstance(payload, dict):
        for key in _NAME_KEYS:
            value = payload.get(key)
            if isinstance(value, str) and value and "name_zh" not in payload:
                localized = resolve_player_name_zh(value)
                if localized:
                    payload["name_zh"] = localized
                    changed = True
                break
        for value in payload.values():
            if isinstance(value, (dict, list)) and inject_player_names(value):
                changed = True
    elif isinstance(payload, list):
        for value in payload:
            if isinstance(value, (dict, list)) and inject_player_names(value):
                changed = True
    return changed


class PlayerNameLocalizationMiddleware:
    """ASGI 中间件：只处理 ``/api/`` 下的非压缩 JSON 响应。"""

    def __init__(self, app, *, enabled: bool = True) -> None:  # noqa: ANN001 - ASGI app
        self.app = app
        self.enabled = enabled

    async def __call__(self, scope, receive, send) -> None:  # noqa: ANN001, ANN201
        if scope["type"] != "http" or not self.enabled or not scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return

        start: dict[str, Any] = {}
        chunks: list[bytes] = []
        passthrough = False

        async def capture(message: dict[str, Any]) -> None:
            nonlocal passthrough
            if message["type"] == "http.response.start":
                headers = {key.lower(): value for key, value in (message.get("headers") or [])}
                content_type = headers.get(b"content-type", b"").decode("latin-1")
                length = headers.get(b"content-length")
                too_large = length is not None and length.isdigit() and int(length) > _MAX_BYTES
                if (
                    int(message.get("status", 200)) != 200
                    or not content_type.startswith("application/json")
                    or b"content-encoding" in headers
                    or too_large
                ):
                    # 非 JSON / 压缩 / 超大响应：原样透传，不缓冲。
                    passthrough = True
                    await send(message)
                    return
                start.update(message)
                return
            if message["type"] == "http.response.body":
                if passthrough:
                    await send(message)
                    return
                chunks.append(message.get("body", b""))
                if not message.get("more_body", False):
                    await self._flush(start, b"".join(chunks), send)
                return
            await send(message)

        await self.app(scope, receive, capture)

    async def _flush(self, start: dict[str, Any], body: bytes, send: Send) -> None:
        headers = {key.lower(): value for key, value in (start.get("headers") or [])}
        if 0 < len(body) <= _MAX_BYTES:
            try:
                payload = json.loads(body)
            except ValueError:
                payload = None
            if payload is not None and inject_player_names(payload):
                body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                headers[b"content-length"] = str(len(body)).encode("ascii")
        message = {**start, "headers": [(key, value) for key, value in headers.items()]}
        await send(message)
        await send({"type": "http.response.body", "body": body, "more_body": False})
