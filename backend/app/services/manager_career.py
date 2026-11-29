"""V4.3 Phase 5：经理识别与俱乐部切换。

任务书 §八 的落地边界：

* **经理任期是区间，不是字段**：每次执教俱乐部变化关闭旧区间、开启新区间；
  A→B→A 产生三段，旧区间保留原始俱乐部/经理标识，绝不被新俱乐部覆盖；
* **经理身份只来自真实证据**：Reader 上报的 ``SaveEvidence.metadata_json.detail`` 或用户显式输入；
  读不到就 ``manager_status='unknown'``，依赖经理的归因结论标记 BLOCKED，不按存档名推断；
* **幂等**：同一俱乐部重复同步（导入、定时任务）不会新增区间；
* **隔离**：所有查询按 ``save_id`` 过滤；旧任务/旧诊断通过区间 ID 判定是否仍然适用。
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Club, FmSave, ManagerCareerSpell, SaveEvidence
from ..services import game_clock
from ..utils import iso, utcnow

MANAGER_KNOWN = "known"
MANAGER_UNKNOWN = "unknown"

#: 身份状态机（任务书 §4.4）。状态语义固定，名称与既有项目大小写保持一致。
IDENTITY_VERIFIED = "VERIFIED"
IDENTITY_PENDING = "PENDING_CONFIRMATION"
IDENTITY_CHANGED = "CHANGED"
IDENTITY_UNAVAILABLE = "UNAVAILABLE"
IDENTITY_CONFLICT = "CONFLICT"

SPELL_SOURCES = ("import", "manual", "payload", "reader", "unknown")

#: 表示“调用方没有显式传入经理名”，与显式传入 ``None``（清除）区分。
UNSET: Any = object()


def _season_of(game_date: str | None) -> str | None:
    if not game_date:
        return None
    try:
        year, month = int(game_date[:4]), int(game_date[5:7])
    except (ValueError, TypeError):
        return None
    return f"{year}/{str(year + 1)[-2:]}" if month >= 7 else f"{year - 1}/{str(year)[-2:]}"


def resolve_manager_from_evidence(session: Session, save_id: int) -> dict[str, Any]:
    """从已有存档身份证据读取经理名；只认 Reader 明确上报的字段，绝不推断。"""
    row = session.scalar(
        select(SaveEvidence)
        .where(SaveEvidence.fm_save_id == save_id)
        .order_by(SaveEvidence.observed_at.desc(), SaveEvidence.id.desc())
        .limit(1)
    )
    if row is not None:
        try:
            detail = json.loads(row.metadata_json or "{}").get("detail") or {}
        except json.JSONDecodeError:
            detail = {}
        if isinstance(detail, dict):
            for key in ("manager_name", "manager", "human_manager"):
                value = detail.get(key)
                if isinstance(value, str) and value.strip():
                    return {
                        "status": MANAGER_KNOWN,
                        "name": value.strip(),
                        "source": f"save_evidence:{row.evidence_type}",
                        "confidence": "low",
                    }
    return {"status": MANAGER_UNKNOWN, "name": None, "source": "not_available", "confidence": "none"}


def _current_spell_row(session: Session, save_id: int) -> ManagerCareerSpell | None:
    return session.scalar(
        select(ManagerCareerSpell)
        .where(ManagerCareerSpell.fm_save_id == save_id, ManagerCareerSpell.is_current.is_(True))
        .order_by(ManagerCareerSpell.id.desc())
        .limit(1)
    )


def resolve_manager_identity(session: Session, save_id: int) -> dict[str, Any]:
    """当前经理身份：优先已记录的区间，其次 Reader 证据，最后明确 unknown。"""
    current = _current_spell_row(session, save_id)
    if current is not None and current.manager_status == MANAGER_KNOWN and current.manager_name:
        return {
            "status": MANAGER_KNOWN,
            "name": current.manager_name,
            "source": f"career_spell:{current.id}",
            "confidence": current.confidence,
        }
    return resolve_manager_from_evidence(session, save_id)


def _club_snapshot(session: Session, save_id: int) -> dict[str, Any] | None:
    """当前执教俱乐部；优先存档指针，其次旧的 is_user_club 派生标记。"""
    save = session.get(FmSave, save_id)
    if save is None:
        return None
    club = session.get(Club, save.user_club_id) if save.user_club_id is not None else None
    if club is None:
        club = session.scalar(
            select(Club)
            .where(Club.fm_save_id == save_id, Club.is_user_club.is_(True))
            .order_by(Club.id)
            .limit(1)
        )
    if club is None:
        return None
    return {
        "club_id": club.id,
        "club_uid": club.uid,
        "club_name": club.name,
        "source": save.user_club_source or "unknown",
    }


def _game_date(session: Session, save_id: int) -> date | None:
    clock = game_clock.resolve(session, save_id)
    return None if clock.is_fallback else clock.game_date


def _serialize(row: ManagerCareerSpell) -> dict[str, Any]:
    return {
        "id": row.id,
        "save_id": row.fm_save_id,
        "club_id": row.club_id,
        "club_uid": row.club_uid,
        "club_name": row.club_name,
        "manager_name": row.manager_name,
        "manager_status": row.manager_status,
        "season": row.season,
        "start_game_date": row.start_game_date.isoformat() if row.start_game_date else None,
        "end_game_date": row.end_game_date.isoformat() if row.end_game_date else None,
        "start_observed_at": iso(row.start_observed_at),
        "end_observed_at": iso(row.end_observed_at) if row.end_observed_at else None,
        "source": row.source,
        "confidence": row.confidence,
        "is_current": bool(row.is_current),
        "evidence": json.loads(row.evidence_json or "{}"),
    }


def _append_evidence(row: ManagerCareerSpell, event: dict[str, Any]) -> None:
    try:
        payload = json.loads(row.evidence_json or "{}")
    except json.JSONDecodeError:
        payload = {}
    events = payload.get("events") if isinstance(payload.get("events"), list) else []
    events.append({**event, "at": iso(utcnow())})
    payload["events"] = events
    row.evidence_json = json.dumps(payload, ensure_ascii=False, sort_keys=True)


def sync_career(
    session: Session,
    save_id: int,
    *,
    trigger: str = "import",
    manager_name: Any = UNSET,
    source: str | None = None,
) -> dict[str, Any]:
    """同步一次经理任期：俱乐部变化即关闭旧区间、开启新区间。

    返回值 ``action`` ∈ ``opened / switched / unchanged / manager_updated / closed / unresolved``。
    """
    club = _club_snapshot(session, save_id)
    game_date = _game_date(session, save_id)
    now = utcnow()
    source_value = source or ("manual" if trigger == "club_switch" else "import")
    if source_value not in SPELL_SOURCES:
        source_value = "import"

    manager = resolve_manager_identity(session, save_id)
    if manager_name is not UNSET:
        name = str(manager_name).strip() if manager_name else ""
        manager = (
            {
                "status": MANAGER_KNOWN,
                "name": name,
                "source": "manual",
                "confidence": "high",
            }
            if name
            else {"status": MANAGER_UNKNOWN, "name": None, "source": "manual", "confidence": "none"}
        )

    current = _current_spell_row(session, save_id)
    if club is None:
        if current is not None:
            current.is_current = False
            current.end_observed_at = now
            current.end_game_date = game_date
            _append_evidence(current, {"event": "closed", "reason": "club_unresolved", "trigger": trigger})
            session.commit()
            session.refresh(current)
            return {
                "action": "closed",
                "spell": _serialize(current),
                "manager": manager,
                "warnings": ["执教俱乐部未确认，经理任期已关闭"],
            }
        return {
            "action": "unresolved",
            "spell": None,
            "manager": manager,
            "warnings": ["执教俱乐部未确认，无法建立经理任期"],
        }

    if current is None or current.club_id != club["club_id"]:
        previous = _serialize(current) if current is not None else None
        if current is not None:
            current.is_current = False
            current.end_observed_at = now
            current.end_game_date = game_date
            _append_evidence(
                current,
                {"event": "closed", "reason": "club_switch", "next_club_id": club["club_id"], "trigger": trigger},
            )
        row = ManagerCareerSpell(
            fm_save_id=save_id,
            club_id=club["club_id"],
            club_uid=club["club_uid"],
            club_name=club["club_name"],
            manager_name=manager.get("name"),
            manager_status=str(manager["status"]),
            season=_season_of(game_date.isoformat() if game_date else None),
            start_game_date=game_date,
            start_observed_at=now,
            source=source_value,
            confidence=str(manager.get("confidence") or "none"),
            is_current=True,
            evidence_json=json.dumps(
                {
                    "events": [
                        {
                            "event": "opened",
                            "trigger": trigger,
                            "club_source": club["source"],
                            "at": iso(now),
                        }
                    ]
                },
                ensure_ascii=False,
                sort_keys=True,
            ),
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        return {
            "action": "opened" if previous is None else "switched",
            "spell": _serialize(row),
            "previous_spell": previous,
            "manager": manager,
            "warnings": [] if manager["status"] == MANAGER_KNOWN else ["经理身份未知：依赖经理的归因结论标记为 BLOCKED"],
        }

    # 同一俱乐部：不新增区间；只有拿到新的真实经理名时才补充区间字段。
    if manager["status"] == MANAGER_KNOWN and (
        current.manager_name != manager["name"] or current.manager_status != MANAGER_KNOWN
    ):
        current.manager_name = manager["name"]
        current.manager_status = MANAGER_KNOWN
        current.confidence = str(manager.get("confidence") or "low")
        _append_evidence(current, {"event": "manager_identified", "source": manager.get("source"), "trigger": trigger})
        session.commit()
        session.refresh(current)
        return {"action": "manager_updated", "spell": _serialize(current), "manager": manager, "warnings": []}

    return {
        "action": "unchanged",
        "spell": _serialize(current),
        "manager": manager,
        "warnings": [] if manager["status"] == MANAGER_KNOWN else ["经理身份未知：依赖经理的归因结论标记为 BLOCKED"],
    }


def current_spell(session: Session, save_id: int) -> dict[str, Any] | None:
    row = _current_spell_row(session, save_id)
    return _serialize(row) if row is not None else None


def career_history(session: Session, save_id: int, limit: int = 50) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(ManagerCareerSpell)
        .where(ManagerCareerSpell.fm_save_id == save_id)
        .order_by(ManagerCareerSpell.start_observed_at.desc(), ManagerCareerSpell.id.desc())
        .limit(limit)
    )
    return [_serialize(row) for row in rows]


def spell_is_current(session: Session, save_id: int, spell_id: int | None) -> bool | None:
    """校验某段任期是否仍是当前区间；``None`` 表示调用方没有绑定区间。"""
    if spell_id is None:
        return None
    row = session.get(ManagerCareerSpell, int(spell_id))
    return bool(row is not None and row.fm_save_id == save_id and row.is_current)


def manager_identity_state(session: Session, save_id: int) -> dict[str, Any]:
    """身份状态机：Reader 真实证据 + 已确认俱乐部才允许 ``VERIFIED``。

    手动输入只能是 ``PENDING_CONFIRMATION``；Reader 断开或读不到经理时为
    ``UNAVAILABLE``；区间记录与最新证据经理名不同为 ``CONFLICT``。
    ``transition=CHANGED`` 表示当前区间由俱乐部切换开启，用于前端提示，不代替身份证据。
    """
    manager = resolve_manager_identity(session, save_id)
    reader = resolve_manager_from_evidence(session, save_id)
    spell = current_spell(session, save_id)
    club = _club_snapshot(session, save_id)
    clock = game_clock.resolve(session, save_id)
    game_date = None if clock.is_fallback else clock.game_date.isoformat()
    spell_count = int(
        session.scalar(
            select(func.count())
            .select_from(ManagerCareerSpell)
            .where(ManagerCareerSpell.fm_save_id == save_id)
        )
        or 0
    )
    evidence = (spell or {}).get("evidence") or {}
    events = evidence.get("events") if isinstance(evidence, dict) else []
    events = events if isinstance(events, list) else []
    last_event = events[-1] if events else {}
    transition = (
        IDENTITY_CHANGED
        if last_event.get("event") == "opened" and last_event.get("trigger") == "club_switch"
        else "UNCHANGED"
    )

    source = str(manager.get("source") or (spell or {}).get("source") or "not_available")
    manager_verified = (
        manager["status"] == MANAGER_KNOWN
        and reader["status"] == MANAGER_KNOWN
        and bool(reader.get("name"))
        and reader.get("name") == manager.get("name")
    )
    conflicts: list[str] = []
    if (
        spell is not None
        and spell.get("manager_name")
        and reader["status"] == MANAGER_KNOWN
        and reader.get("name")
        and reader["name"] != spell["manager_name"]
    ):
        conflicts.append("区间经理名与 Reader 最新证据不一致")

    if manager["status"] != MANAGER_KNOWN:
        state = IDENTITY_UNAVAILABLE
    elif conflicts:
        state = IDENTITY_CONFLICT
    elif club is None or not manager_verified:
        state = IDENTITY_PENDING
    else:
        state = IDENTITY_VERIFIED

    return {
        "save_id": save_id,
        "state": state,
        "transition": transition,
        "manager": {
            "name": manager.get("name"),
            "status": manager["status"],
            "source": manager.get("source"),
            "confidence": manager.get("confidence"),
            "verified": manager_verified,
            "stable_id": None,
        },
        "club": club,
        "game_date": game_date,
        "game_date_source": clock.source,
        "career_spell_id": (spell or {}).get("id"),
        "spell_count": spell_count,
        "observed_at": iso(utcnow()),
        "evidence": {"source": source, "last_event": last_event},
        "conflicts": conflicts,
        "blocked_reasons": (
            []
            if state == IDENTITY_VERIFIED
            else ["身份未达到 VERIFIED，不自动切换俱乐部，也不把结果当作自动识别"]
        ),
    }


def sync_career_with_context(
    session: Session,
    save_id: int,
    *,
    trigger: str = "manual",
    manager_name: Any = UNSET,
    source: str | None = None,
) -> dict[str, Any]:
    """同步任期并在俱乐部变化时自动重建诊断上下文。

    旧俱乐部诊断/建议通过 ``career_spell_id`` 隔离；这里只追加新快照，不覆盖历史。
    """
    result = sync_career(session, save_id, trigger=trigger, manager_name=manager_name, source=source)
    if result["action"] in {"opened", "switched"}:
        from .squad_diagnostics import capture_diagnostic

        result["diagnostic"] = capture_diagnostic(
            session,
            save_id,
            trigger="club_switch" if result["action"] == "switched" else "import",
        )
    result["identity"] = manager_identity_state(session, save_id)
    return result


def career_status(session: Session, save_id: int) -> dict[str, Any]:
    """用户可见的「当前经理/俱乐部 + 是否可归因」。"""
    spell = current_spell(session, save_id)
    manager = resolve_manager_identity(session, save_id)
    spell_count = int(
        session.scalar(
            select(func.count())
            .select_from(ManagerCareerSpell)
            .where(ManagerCareerSpell.fm_save_id == save_id)
        )
        or 0
    )
    blocked: list[dict[str, Any]] = []
    warnings: list[str] = []
    if spell is None:
        warnings.append("执教俱乐部未确认，尚未建立经理任期")
    if manager["status"] != MANAGER_KNOWN:
        blocked.append(
            {
                "code": "manager_identity_unknown",
                "message": "Reader 未提供经理身份，涉及经理的归因结论标记为 BLOCKED",
            }
        )
        warnings.append("经理身份未知：只使用俱乐部与阵容证据，不做经理归因")
    return {
        "save_id": save_id,
        "club_status": "resolved" if spell is not None else "unresolved",
        "manager": manager,
        "manager_verdict": "resolved" if manager["status"] == MANAGER_KNOWN else "blocked",
        "current_spell": spell,
        "spell_count": spell_count,
        "switch_count": max(spell_count - 1, 0),
        "blocked_reasons": blocked,
        "warnings": warnings,
    }
