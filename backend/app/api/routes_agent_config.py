"""AI 模型配置 API（V6.6.5）：客户自带 API Key 的录入、测试与状态查询。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..agent_runtime import ai_settings

router = APIRouter()


class AgentConfigPayload(BaseModel):
    """界面提交的 AI 模型配置；Key 可选，供“只改模型名”的场景使用。"""

    enabled: bool = False
    preset: str | None = Field(default=None, max_length=32)
    base_url: str | None = Field(default=None, max_length=500)
    chat_path: str | None = Field(default=None, max_length=200)
    model: str | None = Field(default=None, max_length=120)
    provider_id: str | None = Field(default=None, max_length=64)
    api_key: str | None = Field(default=None, max_length=400)
    clear_api_key: bool = False


@router.get("/agent/config", summary="AI 模型配置状态")
def get_agent_config() -> dict[str, Any]:
    """返回当前生效的模型、地址与 Key 掩码。"""
    return ai_settings.status()


@router.put("/agent/config", summary="保存 AI 模型配置")
def put_agent_config(payload: AgentConfigPayload) -> dict[str, Any]:
    """保存到本机数据目录并立即生效；未提交的字段保持原值。"""
    values: dict[str, Any] = {"agent_llm_enabled": payload.enabled}
    if payload.preset:
        values.update(ai_settings.preset_values(payload.preset))
    if payload.base_url and payload.base_url.strip():
        values["agent_llm_base_url"] = payload.base_url.strip()
    if payload.chat_path and payload.chat_path.strip():
        values["agent_llm_chat_path"] = payload.chat_path.strip()
    if payload.model and payload.model.strip():
        values["agent_llm_model"] = payload.model.strip()
    if payload.provider_id and payload.provider_id.strip():
        values["agent_llm_provider_id"] = payload.provider_id.strip()
    if payload.clear_api_key:
        values["agent_llm_api_key"] = None
    elif payload.api_key:
        values["agent_llm_api_key"] = payload.api_key.strip()
    ai_settings.save(values)
    return ai_settings.status()


@router.post("/agent/config/test", summary="测试 AI 连接")
def test_agent_config(payload: AgentConfigPayload | None = None) -> dict[str, Any]:
    """用一次最小请求验证 Base URL、模型与 Key；不写入任何配置。"""
    import httpx

    data = payload or AgentConfigPayload()
    preset = ai_settings.preset_values(data.preset)
    current = ai_settings.status()
    base_url = (data.base_url or preset.get("agent_llm_base_url") or current["base_url"] or "").strip()
    chat_path = (
        data.chat_path or preset.get("agent_llm_chat_path") or current["chat_path"] or "/v1/chat/completions"
    ).strip()
    model = (data.model or preset.get("agent_llm_model") or current["model"] or "").strip()
    api_key = (data.api_key or ai_settings.settings_api_key() or "").strip()
    if not base_url or not model:
        return {"ok": False, "message": "请先填写 Base URL 与模型名", "status_code": None}
    if not api_key:
        return {"ok": False, "message": "请先填写 API Key", "status_code": None}
    url = base_url.rstrip("/") + "/" + chat_path.lstrip("/")
    try:
        response = httpx.post(
            url,
            json={
                "model": model,
                "messages": [{"role": "user", "content": "ping"}],
                "max_tokens": 1,
            },
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=20.0,
        )
    except httpx.HTTPError as exc:
        return {"ok": False, "message": f"连接失败：{type(exc).__name__}", "status_code": None}
    if response.status_code == 200:
        return {"ok": True, "message": f"连接成功（{model}）", "status_code": 200}
    return {
        "ok": False,
        "message": f"服务返回 {response.status_code}，请检查 Key、模型名与地址",
        "status_code": response.status_code,
    }
