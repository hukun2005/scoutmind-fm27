"""V4.2.1 P4: the autonomous planner must not perform writes or decide offer amounts."""

from __future__ import annotations

import json

import pytest

from app.agents.llm_planner import PlannerError, WRITE_TOOLS, plan_with_llm


def test_write_tools_are_never_exposed_to_the_planner(db, save) -> None:
    captured: dict[str, str] = {}

    def client(messages):
        captured["system"] = messages[0]["content"]
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "tool_calls": [
                                    {
                                        "tool": "record_negotiation",
                                        "arguments": {"negotiation_id": 1, "event_type": "note", "note": "AI 自动写入"},
                                    }
                                ]
                            }
                        )
                    }
                }
            ],
            "usage": {},
        }

    with pytest.raises(PlannerError):
        plan_with_llm(db, save.id, "记录一笔谈判", client=client)

    system = captured["system"]
    for name in WRITE_TOOLS:
        assert name not in system
    assert "不要决定或提交任何报价金额" in system
