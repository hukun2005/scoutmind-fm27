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
from datetime import date, datetime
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


def resolve_manager_from_evidence(
    session: Session,
    save_id: int,
    *,
    not_before: datetime | None = None,
    club_uid: int | str | None = None,
) -> dict[str, Any]:
    """从已有存档身份证据读取经理名；只认 Reader 明确上报的字段，绝不推断。

    ``not_before`` 与 ``club_uid`` 用于把证据限定在当前任期：俱乐部切换后，
    切换前的旧证据不能用来证明新俱乐部的经理，否则会把前任经理错误归到新球队。
    """
    rows = session.scalars(
        select(SaveEvidence)
        .where(SaveEvidence.fm_save_id == save_id)
        .order_by(SaveEvidence.observed_at.desc(), SaveEvidence.id.desc())
        .limit(20)
    ).all()
    for row in rows:
        if not_before is not None and row.observed_at is not None and row.observed_at < not_before:
            continue
        try:
            detail = json.loads(row.metadata_json or "{}").get("detail") or {}
        except json.JSONDecodeError:
            detail = {}
        if not isinstance(detail, dict):
            continue
        if club_uid is not None:
            evidence_club = next(
                (
                    detail.get(key)
                    for key in ("club_uid", "user_club_uid", "club_id", "user_club_id")
                    if detail.get(key) is not None
                ),
                None,
            )
            if evidence_club is not None:
                # 俱乐部 UID 在不同来源可能是数字或字符串（如 "C2"），统一按字符串比较。
                if str(evidence_club).strip().casefold() != str(club_uid).strip().casefold():
                    continue
        for key in ("manager_name", "manager", "human_manager"):
            value = detail.get(key)
            if isinstance(value, str) and value.strip():
                return {
                    "status": MANAGER_KNOWN,
                    "name": value.strip(),
                    "source": f"save_evidence:{row.evidence_type}",
                    "confidence": "low",
                    "observed_at": iso(row.observed_at),
                }
    return {
        "status": MANAGER_UNKNOWN,
        "name": None,
        "source": "not_available",
        "confidence": "none",
        "observed_at": None,
    }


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
    current = _current_spell_row(session, save_id)

    if source:
        source_value = source
    elif manager_name is not UNSET or trigger == "manual":
        source_value = "manual"
    else:
        source_value = "import"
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
    elif current is not None:
        # 同一任期内，只接受当前区间开始之后、且俱乐部匹配的 Reader 证据，
        # 这样经理在任期内变化时可以更新，旧俱乐部的证据不会串到新任期。
        reader = resolve_manager_from_evidence(
            session,
            save_id,
            not_before=current.start_observed_at,
            club_uid=current.club_uid,
        )
        if reader["status"] == MANAGER_KNOWN:
            manager = reader
    if source_value == "import" and str(manager.get("source") or "").startswith("save_evidence"):
        source_value = "reader"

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
        if previous is not None and manager_name is UNSET:
            # 俱乐部切换：旧任期/旧证据不能证明新俱乐部的经理，必须重新读取。
            manager = resolve_manager_from_evidence(session, save_id, not_before=now)
            if source_value == "reader":
                source_value = "import"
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
                            "previous_club_id": previous.get("club_id") if previous else None,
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
        if manager.get("source") == "manual":
            current.source = "manual"
        elif str(manager.get("source") or "").startswith("save_evidence"):
            current.source = "reader"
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
    row = _current_spell_row(session, save_id)
    spell = _serialize(row) if row is not None else None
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
    opened = next(
        (event for event in events if isinstance(event, dict) and event.get("event") == "opened"),
        {},
    )
    # 只要当前区间是由俱乐部切换开启的，就持续标记为“已变化”，
    # 不能在追加 manager_identified 事件后丢失该信号。
    switched = bool(opened.get("previous_club_id") is not None or opened.get("trigger") == "club_switch")
    transition = IDENTITY_CHANGED if switched else "UNCHANGED"

    # 切换后的任期只承认切换之后产生、且俱乐部匹配的证据；手动确认的任期也只承认
    # 确认之后的证据（避免更早的旧证据把人工确认“洗成”自动验证）；初始自动任期允许已有证据。
    manual_spell = spell is not None and spell.get("source") == "manual"
    reader = resolve_manager_from_evidence(
        session,
        save_id,
        not_before=row.start_observed_at if (row is not None and (switched or manual_spell)) else None,
        club_uid=row.club_uid if row is not None else None,
    )
    if spell is not None and spell.get("manager_status") == MANAGER_KNOWN and spell.get("manager_name"):
        manager = {
            "status": MANAGER_KNOWN,
            "name": spell["manager_name"],
            "source": f"career_spell:{spell['id']}",
            "confidence": spell.get("confidence"),
            "observed_at": spell.get("start_observed_at"),
        }
    elif reader["status"] == MANAGER_KNOWN:
        manager = reader
    else:
        manager = {
            "status": MANAGER_UNKNOWN,
            "name": None,
            "source": "not_available",
            "confidence": "none",
            "observed_at": None,
        }
    manager_verified = (
        manager["status"] == MANAGER_KNOWN
        and reader["status"] == MANAGER_KNOWN
        and bool(reader.get("name"))
        and str(reader["name"]).casefold() == str(manager.get("name")).casefold()
    )

    conflicts: list[str] = []
    if (
        spell is not None
        and spell.get("manager_name")
        and reader["status"] == MANAGER_KNOWN
        and reader.get("name")
        and str(reader["name"]).casefold() != str(spell["manager_name"]).casefold()
    ):
        conflicts.append("区间经理名与 Reader 最新证据不一致")
    if spell is not None and club is not None and spell.get("club_id") != club.get("club_id"):
        conflicts.append("当前任期俱乐部与存档任教俱乐部不一致")

    if conflicts:
        state = IDENTITY_CONFLICT
    elif switched and not manager_verified:
        state = IDENTITY_CHANGED
    elif manager["status"] != MANAGER_KNOWN:
        state = IDENTITY_UNAVAILABLE
    elif club is None or not manager_verified:
        state = IDENTITY_PENDING
    else:
        state = IDENTITY_VERIFIED

    blocked_reasons: list[str] = []
    if state == IDENTITY_CONFLICT:
        blocked_reasons = ["检测到相互冲突的经理/俱乐部证据，禁止自动切换与自动归因"]
    elif state == IDENTITY_CHANGED:
        blocked_reasons = ["已检测到执教俱乐部变化，新俱乐部身份尚未验证"]
    elif state == IDENTITY_UNAVAILABLE:
        blocked_reasons = ["Reader 未提供可靠的经理身份，涉及经理的结论标记为数据缺失"]
    elif state == IDENTITY_PENDING:
        blocked_reasons = ["经理身份尚未验证，请确认后继续"]

    return {
        "save_id": save_id,
        "state": state,
        "transition": transition,
        "switched": switched,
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
        "evidence": {
            "source": reader.get("source"),
            "spell_source": (spell or {}).get("source"),
            "reader_observed_at": reader.get("observed_at"),
            "last_event": events[-1] if events else {},
        },
        "conflicts": conflicts,
        "blocked_reasons": blocked_reasons,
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
    identity = manager_identity_state(session, save_id)
    spell = current_spell(session, save_id)
    # 使用状态机作用域内的经理身份，避免俱乐部切换后回退到旧俱乐部的 Reader 证据。
    manager = identity["manager"]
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
    club = identity.get("club")
    if spell is None:
        # 俱乐部已识别但经理身份未验证时，不能笼统说“俱乐部未确认”。
        if club is not None:
            warnings.append("已识别执教俱乐部，但尚未建立经理任期（经理身份未验证）")
        else:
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
        "club_status": "resolved" if club is not None else "unresolved",
        "manager": manager,
        "manager_verdict": "resolved" if manager["status"] == MANAGER_KNOWN else "blocked",
        "current_spell": spell,
        "spell_count": spell_count,
        "switch_count": max(spell_count - 1, 0),
        "blocked_reasons": blocked,
        "warnings": warnings,
    }
