"""V4.3.2 Phase 1.1：统一的 Current Club Context。

所有 Agent、分析工具和前端页面都从这里读取「当前存档 / 当前经理 / 当前俱乐部 / 当前赛季 /
游戏日期 / 数据版本 / 最近诊断 / 最近同步 / 待处理建议」，避免各自猜测当前俱乐部。

设计约束：

* 只读，不写任何业务表；
* 缺失值保留 ``None`` 并写入 ``warnings``，绝不用电脑时间或 0 冒充真实数据；
* ``context_version`` 只由身份类信号组成（存档代次、任期、俱乐部、经理状态），用于任务隔离；
  ``data_version`` 由阵容/财务/战术模块内容摘要组成，用于判断数据是否变化。
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Club, FmSave, PlayerInstance, PlayerSnapshot, SaveWriteGate, SquadAssignment
from . import game_clock, manager_career, squad_diagnostics

CONTEXT_ALGORITHM_VERSION = "club-context-1"


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def season_of(game_date: str | date | None) -> str | None:
    """FM 赛季口径：7 月及以后属于 ``YYYY/YY+1``，否则属于上一赛季。"""
    if not game_date:
        return None
    text = game_date.isoformat() if isinstance(game_date, date) else str(game_date)
    try:
        year, month = int(text[:4]), int(text[5:7])
    except (TypeError, ValueError):
        return None
    return f"{year}/{str(year + 1)[-2:]}" if month >= 7 else f"{year - 1}/{str(year)[-2:]}"


def _generation(session: Session, save_id: int) -> int | None:
    value = session.scalar(select(SaveWriteGate.generation).where(SaveWriteGate.fm_save_id == save_id))
    return None if value is None else int(value)


def identity_snapshot(session: Session, save_id: int) -> dict[str, Any]:
    """任务隔离所需的身份信号；不触发阵容/财务的全量读取。"""
    save = session.get(FmSave, save_id)
    if save is None:
        raise ValueError(f"save {save_id} not found")
    spell = manager_career.current_spell(session, save_id) or {}
    club = manager_career._club_snapshot(session, save_id)  # noqa: SLF001 - 同一服务域内复用
    return {
        "save_id": save_id,
        "save_generation": _generation(session, save_id),
        "career_spell_id": spell.get("id"),
        "club_id": (club or {}).get("club_id"),
        "club_uid": (club or {}).get("club_uid"),
        "manager_status": spell.get("manager_status"),
    }


def context_version(session: Session, save_id: int) -> str:
    """身份类上下文版本；俱乐部/任期/存档代次/经理状态任一变化都会改变。"""
    return context_version_from(identity_snapshot(session, save_id))


def context_version_from(snapshot: dict[str, Any]) -> str:
    """由 :func:`identity_snapshot` 的结果计算版本，避免调用方重复查询。"""
    return _digest(snapshot)


def data_versions(session: Session, save_id: int) -> dict[str, Any]:
    """阵容/合同/工资/可用性/市场/战术模块的内容摘要与数据版本。"""
    inputs = squad_diagnostics.collect_context_inputs(session, save_id)
    modules = dict(inputs.get("module_digests") or {})
    data_version = _digest(
        {
            "snapshot_count": inputs.get("snapshot_count"),
            "game_date": inputs.get("game_date"),
            "modules": modules,
        }
    )
    return {
        "data_version": data_version,
        "roster_version": modules.get("squad"),
        "ability_version": modules.get("ability"),
        "contract_version": modules.get("contracts"),
        "wage_version": modules.get("wages"),
        "availability_version": modules.get("availability"),
        "market_version": modules.get("market"),
        "tactics_version": modules.get("tactics"),
        "snapshot_count": inputs.get("snapshot_count"),
        "unavailable_signals": list(inputs.get("unavailable_signals") or []),
    }


def latest_data_version(session: Session, save_id: int) -> str | None:
    """最近一次阵容诊断的输入指纹；任务创建时记录，用于追溯数据版本。"""
    latest = squad_diagnostics.latest_diagnostic(session, save_id)
    return str(latest["fingerprint"]) if latest else None


def _squad_status(session: Session, save_id: int, club_id: int | None) -> tuple[dict[str, int], Any, str]:
    """本队阵容的梯队计数与同步状态；没有归属数据时明确返回空/部分状态，不伪造人数。"""
    if club_id is None:
        return {}, None, "SQUAD_NOT_AVAILABLE"
    rows = session.execute(
        select(SquadAssignment.squad_type, func.count(SquadAssignment.id), func.max(SquadAssignment.observed_at))
        .where(SquadAssignment.fm_save_id == save_id, SquadAssignment.club_id == club_id)
        .group_by(SquadAssignment.squad_type)
    ).all()
    counts = {str(squad_type): int(count) for squad_type, count, _observed in rows}
    last = max((observed for _type, _count, observed in rows if observed is not None), default=None)
    if not counts:
        return counts, None, "SQUAD_EMPTY"
    if counts.get("senior", 0) > 0:
        return counts, last, "SQUAD_READY"
    return counts, last, "PARTIAL_DATA"


def _last_sync(session: Session, save_id: int) -> dict[str, Any] | None:
    observed = session.scalar(
        select(func.max(PlayerSnapshot.observed_at))
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(PlayerInstance.fm_save_id == save_id)
    )
    return {"observed_at": observed.isoformat() if observed else None} if observed else None


def _pending_suggestions(session: Session, save_id: int, spell_id: Any, limit: int = 5) -> list[dict[str, Any]]:
    """当前任期内尚未采纳的 AI 建议；历史任期的建议不作为当前建议。"""
    from .decision_learning import decision_history

    items = [
        item
        for item in decision_history(session, save_id, limit=50)
        if item.get("status") == "proposed"
        and (spell_id is None or item.get("career_spell_id") in (None, spell_id))
    ]
    return items[:limit]


def build(session: Session, save_id: int, *, include_versions: bool = True) -> dict[str, Any]:
    """组装完整上下文；无数据时返回明确的 None / warnings，不伪造。"""
    save = session.get(FmSave, save_id)
    if save is None:
        raise ValueError(f"save {save_id} not found")
    clock = game_clock.resolve(session, save_id)
    identity = manager_career.manager_identity_state(session, save_id)
    club_row = session.get(Club, save.user_club_id) if save.user_club_id is not None else None
    club = None
    if club_row is not None:
        club = {
            "id": club_row.id,
            "uid": club_row.uid,
            "name": club_row.name,
            "league": club_row.league,
            "nation": club_row.nation,
        }
    spell = manager_career.current_spell(session, save_id)
    diagnostics = squad_diagnostics.diagnosis_status(session, save_id)
    snapshot = identity_snapshot(session, save_id)
    versions = data_versions(session, save_id) if include_versions else {}
    squad_counts, squad_last, squad_status = _squad_status(
        session, save_id, save.user_club_id
    )
    compatibility: dict[str, Any] | None = None
    if save.game_build:
        try:
            from . import build_compatibility

            compatibility = build_compatibility.describe(session, save.game_build)
        except Exception:  # noqa: BLE001 - 兼容性查询是旁路信息
            compatibility = None
    manager_state = str(identity.get("state") or "")
    warnings: list[str] = []
    if club is None:
        warnings.append("尚未确认当前执教俱乐部，阵容与引援结论不适用")
    if identity.get("state") != manager_career.IDENTITY_VERIFIED:
        warnings.append("经理身份未完全验证，涉及经理归因的结论标记为待确认")
    if clock.is_fallback:
        warnings.append("没有可信游戏日期，依赖时间的结论仅供参考")
    if not diagnostics.get("has_baseline"):
        warnings.append("还没有阵容诊断基线")
    elif diagnostics.get("stale"):
        warnings.append("阵容数据已变化，建议重新诊断")
    if squad_status == "SQUAD_EMPTY" and club is not None:
        warnings.append("本队阵容归属尚未读取，阵容分析暂不完整")
    elif squad_status == "PARTIAL_DATA":
        warnings.append("本队只有部分梯队归属，一线队名单可能不完整")
    game_date = None if clock.is_fallback else clock.game_date.isoformat()
    return {
        "save": {
            "id": save.id,
            "name": save.name,
            "game_version": save.game_version,
            "game_build": save.game_build,
            "generation": snapshot.get("save_generation"),
        },
        "manager": {
            "name": (identity.get("manager") or {}).get("name"),
            "status": (identity.get("manager") or {}).get("status"),
            "verified": (identity.get("manager") or {}).get("verified"),
            "identity_state": identity.get("state"),
            "identity_transition": identity.get("transition"),
            "blocked_reasons": identity.get("blocked_reasons") or [],
        },
        "club": club,
        "league": club.get("league") if club else None,
        "manager_identification_status": (
            "MANAGER_IDENTIFIED"
            if identity.get("state") == manager_career.IDENTITY_VERIFIED
            else ("MANAGER_DETECTED" if (identity.get("manager") or {}).get("name") else "MANAGER_UNRESOLVED")
        ),
        "club_identification_status": "CLUB_IDENTIFIED" if club else "CLUB_UNRESOLVED",
        "squad_sync_status": squad_status,
        "squad_last_synced_at": squad_last.isoformat() if squad_last is not None else None,
        "squad": {
            "total": sum(squad_counts.values()),
            "counts": squad_counts,
        },
        "compatibility_status": (compatibility or {}).get("state"),
        "compatibility": compatibility,
        "season": season_of(game_date),
        "game_date": game_date,
        "game_date_source": clock.source,
        "game_date_confidence": clock.confidence,
        "career_spell": spell,
        "career_spell_id": snapshot.get("career_spell_id"),
        "context_version": _digest(snapshot),
        "data_version": versions.get("data_version"),
        "data_versions": versions,
        "diagnostics": {
            "has_baseline": diagnostics.get("has_baseline"),
            "stale": diagnostics.get("stale"),
            "reason": diagnostics.get("reason"),
            "last_analyzed_at": diagnostics.get("last_analyzed_at"),
            "confidence": diagnostics.get("confidence"),
            "game_date": diagnostics.get("game_date"),
            "last_trigger": diagnostics.get("last_trigger"),
        },
        "last_sync": _last_sync(session, save_id),
        "pending_suggestions": _pending_suggestions(session, save_id, snapshot.get("career_spell_id")),
        "warnings": warnings,
        "algorithm_version": CONTEXT_ALGORITHM_VERSION,
    }


def is_stale(session: Session, save_id: int, expected_version: str | None) -> bool:
    """任务绑定的上下文版本是否已经失效；``None`` 表示调用方没有绑定，不做判定。"""
    if not expected_version:
        return False
    return context_version(session, save_id) != str(expected_version)
