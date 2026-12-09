"""运行时 AI 模型配置（V6.6.5）。

客户可以在界面里录入自己的 OpenAI 兼容 API（Base URL、模型、API Key），配置保存在
本机数据目录的 ``ai_config.json``，重启后自动生效；没有配置文件时沿用环境变量/默认值。
API Key 只保存在本机，状态接口只返回掩码。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..config import settings

FILE_NAME = "ai_config.json"

# 内置服务商预设：界面只让客户选“服务商 + API Key”，地址与模型名自动填好。
PRESETS: dict[str, dict[str, str]] = {
    "deepseek": {
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com",
        "chat_path": "/v1/chat/completions",
        "model": "deepseek-chat",
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "chat_path": "/chat/completions",
        "model": "gpt-4o-mini",
    },
    "kimi": {
        "label": "Kimi（月之暗面）",
        "base_url": "https://api.moonshot.cn/v1",
        "chat_path": "/chat/completions",
        "model": "moonshot-v1-8k",
    },
    "qwen": {
        "label": "通义千问（兼容模式）",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "chat_path": "/chat/completions",
        "model": "qwen-plus",
    },
}


def preset_values(name: str | None) -> dict[str, str]:
    """按服务商名返回地址/模型预设；未知名称返回空字典。"""
    preset = PRESETS.get((name or "").strip().lower())
    if not preset:
        return {}
    return {
        "agent_llm_base_url": preset["base_url"],
        "agent_llm_chat_path": preset["chat_path"],
        "agent_llm_model": preset["model"],
    }

# 允许界面覆盖的字段；其余模型参数（超时、重试、成本）仍由环境变量/默认值控制。
FIELDS: tuple[str, ...] = (
    "agent_llm_enabled",
    "agent_llm_base_url",
    "agent_llm_chat_path",
    "agent_llm_model",
    "agent_llm_api_key",
    "agent_llm_provider_id",
)


def _config_path() -> Path:
    return Path(settings.data_dir) / FILE_NAME


def load() -> dict[str, Any]:
    """读取本机保存的覆盖值；文件缺失或损坏时返回空字典。"""
    try:
        payload = json.loads(_config_path().read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def apply(values: dict[str, Any]) -> None:
    """把覆盖值写入进程级 settings；只接受白名单字段。"""
    for field in FIELDS:
        if field in values:
            value = values[field]
            if field == "agent_llm_enabled":
                value = bool(value)
            setattr(settings, field, value)


def apply_saved() -> None:
    """启动时加载磁盘配置。"""
    stored = load()
    if stored:
        apply(stored)


def save(values: dict[str, Any]) -> dict[str, Any]:
    """合并保存并立即生效；返回保存后的完整覆盖值。"""
    current = load()
    for field in FIELDS:
        if field in values:
            current[field] = values[field]
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(current, ensure_ascii=False, indent=2), "utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        # Windows 上 chmod 只影响只读位；失败不影响功能。
        pass
    apply(current)
    return current


def _detect_preset() -> str:
    """根据当前地址反推服务商；匹配不到时返回 custom。"""
    current = (settings.agent_llm_base_url or "").rstrip("/")
    for name, preset in PRESETS.items():
        if current == preset["base_url"].rstrip("/"):
            return name
    return "custom"


def settings_api_key() -> str:
    """当前生效的 API Key（仅内部使用，不对外返回）。"""
    return (settings.agent_llm_api_key or "").strip()


def status() -> dict[str, Any]:
    """对外状态：不返回明文 Key。"""
    key = (settings.agent_llm_api_key or "").strip()
    if not key:
        hint = ""
    elif len(key) >= 8:
        hint = f"{key[:4]}…{key[-4:]}"
    else:
        hint = "已保存"
    return {
        "configured": bool(settings.agent_llm_enabled and key),
        "enabled": bool(settings.agent_llm_enabled),
        "base_url": settings.agent_llm_base_url,
        "chat_path": settings.agent_llm_chat_path,
        "model": settings.agent_llm_model,
        "provider_id": settings.agent_llm_provider_id,
        "api_key_set": bool(key),
        "api_key_hint": hint,
        "source": "file" if load() else "environment",
        "preset": _detect_preset(),
    }
