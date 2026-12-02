"""断点管理器：每页任务幂等，重复运行不重复导入。

检查点以 JSON 落盘，进程/游戏/系统崩溃后都能从最近完成的页继续；页键由
``session_key + season + window + scope + page_index + fingerprint`` 组成，
同一页即使被重复截图，只要指纹相同就不会二次入库。
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def page_key(
    session_key: str,
    *,
    season: str | None,
    window: str | None,
    scope: str,
    page_index: int,
    fingerprint: str,
) -> str:
    return "|".join(
        [
            session_key,
            season or "-",
            window or "-",
            scope or "-",
            str(page_index),
            fingerprint[:16],
        ]
    )


@dataclass
class CheckpointStore:
    """简单、原子写入的检查点存储。"""

    path: Path
    data: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def load(cls, path: str | Path) -> "CheckpointStore":
        target = Path(path)
        if target.exists():
            try:
                payload = json.loads(target.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                payload = {}
        else:
            payload = {}
        payload.setdefault("sessions", {})
        payload.setdefault("pages", {})
        payload.setdefault("items", {})
        return cls(path=target, data=payload)

    def _flush(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self.data, handle, ensure_ascii=False, indent=2)
            os.replace(temp, self.path)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)

    # ---- 会话 ----
    def open_session(self, session_key: str, **meta: Any) -> dict[str, Any]:
        session = self.data["sessions"].setdefault(
            session_key,
            {"session_key": session_key, "created_at": _now(), "status": "open", "meta": {}},
        )
        session["meta"].update(meta)
        session["updated_at"] = _now()
        self._flush()
        return session

    def close_session(self, session_key: str, status: str = "completed") -> None:
        session = self.data["sessions"].setdefault(session_key, {"session_key": session_key})
        session["status"] = status
        session["updated_at"] = _now()
        self._flush()

    # ---- 页面 ----
    def is_page_done(self, key: str) -> bool:
        record = self.data["pages"].get(key)
        return bool(record and record.get("status") == "done")

    def mark_page(self, key: str, status: str, **payload: Any) -> None:
        record = self.data["pages"].setdefault(key, {"key": key})
        record.update(payload)
        record["status"] = status
        record["updated_at"] = _now()
        self._flush()

    def page_record(self, key: str) -> dict[str, Any] | None:
        return self.data["pages"].get(key)

    # ---- 枚举项（国家/联赛/俱乐部/赛季/窗口）----
    def item_status(self, item_key: str) -> str:
        record = self.data["items"].get(item_key) or {}
        return record.get("status", "pending")

    def mark_item(self, item_key: str, status: str, **payload: Any) -> None:
        record = self.data["items"].setdefault(item_key, {"key": item_key, "attempts": 0})
        record.update(payload)
        record["status"] = status
        if status == "failed":
            record["attempts"] = int(record.get("attempts", 0)) + 1
        record["updated_at"] = _now()
        self._flush()

    def summary(self) -> dict[str, Any]:
        pages = self.data["pages"].values()
        items = self.data["items"].values()
        return {
            "sessions": len(self.data["sessions"]),
            "pages_total": len(self.data["pages"]),
            "pages_done": sum(1 for page in pages if page.get("status") == "done"),
            "pages_failed": sum(1 for page in pages if page.get("status") == "failed"),
            "items_total": len(self.data["items"]),
            "items_done": sum(1 for item in items if item.get("status") == "done"),
            "items_failed": sum(1 for item in items if item.get("status") == "failed"),
        }


__all__ = ["CheckpointStore", "page_key"]
