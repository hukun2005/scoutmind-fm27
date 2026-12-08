"""V6.6.3：JSON 响应统一补球员中文名。"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.localization import player_name_zh
from app.localization.response import PlayerNameLocalizationMiddleware, inject_player_names


def _use_dictionary() -> None:
    player_name_zh.set_user_dictionary({"shared": {"harry": "哈里", "kane": "凯恩"}})


def test_inject_adds_name_zh_and_keeps_original():
    _use_dictionary()
    try:
        payload = {"items": [{"player_name": "Harry Kane", "club": "拜仁"}]}
        assert inject_player_names(payload) is True
        item = payload["items"][0]
        assert item["name_zh"] == "哈里·凯恩"
        assert item["player_name"] == "Harry Kane"
    finally:
        player_name_zh.set_user_dictionary(None)


def test_inject_skips_existing_and_unknown_names():
    _use_dictionary()
    try:
        payload = {
            "items": [
                {"player_name": "Harry Kane", "name_zh": "已有译名"},
                {"player_name": "Zzyzx Quorvath"},
            ]
        }
        assert inject_player_names(payload) is False
        assert payload["items"][0]["name_zh"] == "已有译名"
        assert "name_zh" not in payload["items"][1]
    finally:
        player_name_zh.set_user_dictionary(None)


def test_middleware_localizes_api_json_only():
    _use_dictionary()
    app = FastAPI()
    app.add_middleware(PlayerNameLocalizationMiddleware)

    @app.get("/api/demo")
    def demo() -> dict[str, object]:
        return {"items": [{"player_name": "Harry Kane"}]}

    @app.get("/public/demo")
    def public() -> dict[str, object]:
        return {"items": [{"player_name": "Harry Kane"}]}

    try:
        client = TestClient(app)
        localized = client.get("/api/demo").json()
        assert localized["items"][0]["name_zh"] == "哈里·凯恩"
        untouched = client.get("/public/demo").json()
        assert "name_zh" not in untouched["items"][0]
    finally:
        player_name_zh.set_user_dictionary(None)
