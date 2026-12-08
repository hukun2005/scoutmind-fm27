"""V6.6.5：界面录入 AI 模型配置（客户自带 API Key）。"""

from __future__ import annotations

from app.agent_runtime import ai_settings
from app.config import settings


def _reset() -> None:
    """恢复默认，避免测试之间互相污染。"""
    settings.agent_llm_enabled = False
    settings.agent_llm_api_key = None
    settings.agent_llm_base_url = "https://api.deepseek.com"
    settings.agent_llm_model = "deepseek-chat"
    settings.agent_llm_provider_id = "openai-compatible"
    settings.agent_llm_chat_path = "/v1/chat/completions"
    path = ai_settings._config_path()
    if path.exists():
        path.unlink()


def test_agent_config_defaults_to_unconfigured(client):
    _reset()
    body = client.get("/api/v1/agent/config").json()
    assert body["configured"] is False
    assert body["api_key_set"] is False
    assert body["model"] == "deepseek-chat"


def test_agent_config_saves_key_and_masks_it(client):
    _reset()
    response = client.put(
        "/api/v1/agent/config",
        json={
            "enabled": True,
            "base_url": "https://api.example.com",
            "model": "example-model",
            "api_key": "sk-1234567890abcdef",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["configured"] is True
    assert body["api_key_set"] is True
    assert body["api_key_hint"] == "sk-1…cdef"
    assert body["base_url"] == "https://api.example.com"
    assert body["model"] == "example-model"
    # 本机配置文件已写入，且明文 Key 不通过接口返回。
    assert ai_settings._config_path().exists()
    assert "sk-1234567890abcdef" not in response.text
    _reset()


def test_agent_config_test_endpoint_requires_key(client):
    _reset()
    body = client.post("/api/v1/agent/config/test", json={"enabled": True}).json()
    assert body["ok"] is False
    assert "API Key" in body["message"]
