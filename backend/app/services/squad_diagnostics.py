"""V4.3 Phase 4：持续阵容智能（诊断快照、事件触发、增量计算）。

任务书 §七 的落地边界：

* **首次建基线，后续只算变化**：输入信号（执教俱乐部、阵容人数、快照数量、战术模板、游戏日期）
  完全没变时不写快照、不重算；
* **诊断快照**：结构、位置覆盖、年龄、能力分布、合同、工资、战术适配、短板、机会、数据可信度与时间；
* **触发来源**由调用方传入（导入、日期推进、用户目标更新、俱乐部切换、定时任务），
  本模块只负责幂等捕获与差异；
* **增量**：按输入指纹判定是否需要重算；变化时对比上一快照，输出新增/缓解的风险与变化章节；
* **可解释**：每条风险/机会都来自真实分析结果，缺失数据写入 gaps，不补 0。
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..analytics.squad import squad_overview, user_club
from ..models import PlayerInstance, PlayerSnapshot, SquadDiagnostic, Transfer
from ..services import game_clock
from ..services.manager_career import current_spell
from ..utils import iso, utcnow

ALGORITHM_VERSION = "squad-diagnostics-1"

TRIGGER_TYPES = (
    "manual",
    "import",
    "game_date_change",
    "player_growth",
    "contract_change",
    "transfer_window",
    "key_player_change",
    "objective_change",
    "tactic_change",
    "club_switch",
    "scheduled",
)


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _fingerprint(inputs: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(inputs).encode("utf-8")).hexdigest()


def _season_of(game_date: str | None) -> str | None:
    if not game_date:
        return None
    try:
        year, month = int(game_date[:4]), int(game_date[5:7])
    except (ValueError, TypeError):
        return None
    return f"{year}/{str(year + 1)[-2:]}" if month >= 7 else f"{year - 1}/{str(year)[-2:]}"


def _collect_inputs(session: Session, save_id: int) -> dict[str, Any]:
    """影响阵容结论的最小信号集合；任何一项变化都需要重算。"""
    club = user_club(session, save_id)
    snapshot_query = (
        select(func.count())
        .select_from(PlayerSnapshot)
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(PlayerInstance.fm_save_id == save_id)
    )
    if club is not None:
        snapshot_query = snapshot_query.where(PlayerInstance.club_id == club.id)
    snapshot_count = session.scalar(snapshot_query)
    clock = game_clock.resolve(session, save_id)
    spell = current_spell(session, save_id)
    overview_inputs = {
        "club_id": club.id if club is not None else None,
        "career_spell_id": (spell or {}).get("id"),
        "game_date": None if clock.is_fallback else clock.game_date.isoformat(),
        "game_date_source": clock.source,
        "snapshot_count": int(snapshot_count or 0),
    }
    return overview_inputs


def _confidence(overview: dict[str, Any]) -> str:
    if overview.get("club") is None or not overview.get("squad_size"):
        return "low"
    if overview.get("data_gaps"):
        return "medium"
    return "high"


def _build_payload(session: Session, save_id: int, inputs: dict[str, Any]) -> dict[str, Any]:
    overview = squad_overview(session, save_id)
    gaps = list(overview.get("data_gaps") or [])
    risks = [
        {
            "slot": item.get("slot"),
            "slot_name": item.get("slot_name"),
            "severity": item.get("severity"),
            "status": item.get("status"),
            "suggestion": item.get("suggestion"),
        }
        for item in (overview.get("weakness") or [])
        if isinstance(item, dict)
    ]
    opportunities = []
    for item in overview.get("succession") or []:
        if not isinstance(item, dict):
            continue
        if item.get("verdict") in {"内部有可用接班", "内部有培养对象"}:
            opportunities.append(
                {
                    "player": item.get("player"),
                    "verdict": item.get("verdict"),
                    "ready_now": item.get("ready_now") or [],
                    "external_profile": item.get("external_profile"),
                }
            )
    game_date = inputs.get("game_date")
    return {
        "save_id": save_id,
        "captured_at": iso(utcnow()),
        "game_date": game_date,
        "game_date_source": inputs.get("game_date_source"),
        "season": _season_of(game_date),
        "club": overview.get("club"),
        "confidence": _confidence(overview),
        "algorithm_version": str(overview.get("algorithm_version") or ALGORITHM_VERSION),
        "inputs": inputs,
        "score": overview.get("score"),
        "squad_size": overview.get("squad_size"),
        "sections": {
            "structure": {
                "squad_size": overview.get("squad_size"),
                "score": overview.get("score"),
                "composition": overview.get("composition"),
            },
            "depth": {
                "rows": overview.get("depth") or [],
                "shortfalls": risks,
            },
            "age": overview.get("age_structure"),
            "ability": {"components": overview.get("components") or []},
            "contracts": overview.get("contracts"),
            "wages": overview.get("wage_structure"),
            "tactical_fit": {
                "profile": overview.get("profile"),
                "shortfalls": [item.get("slot_name") for item in risks[:3]],
            },
            "opportunities": opportunities,
        },
        "risks": risks,
        "opportunities": opportunities,
        "data_gaps": gaps,
    }


def _diff(previous: dict[str, Any] | None, current: dict[str, Any]) -> dict[str, Any]:
    if previous is None:
        return {
            "initial": True,
            "recomputed_sections": sorted(current["sections"]),
            "changed_sections": [],
            "new_risks": [item.get("slot_name") for item in current.get("risks") or []],
            "resolved_risks": [],
            "new_opportunities": [item.get("player", {}).get("name") for item in current.get("opportunities") or []],
            "summary": "建立阵容诊断基线",
        }
    changed: list[str] = []
    for key, value in current.get("sections", {}).items():
        if _canonical(value) != _canonical((previous.get("sections") or {}).get(key)):
            changed.append(key)
    previous_risks = {str(item.get("slot")) for item in previous.get("risks") or []}
    current_risks = {str(item.get("slot")) for item in current.get("risks") or []}
    previous_opportunities = {
        str((item.get("player") or {}).get("name")) for item in previous.get("opportunities") or []
    }
    current_opportunities = {
        str((item.get("player") or {}).get("name")) for item in current.get("opportunities") or []
    }
    new_risks = sorted(current_risks - previous_risks)
    resolved_risks = sorted(previous_risks - current_risks)
    new_opportunities = sorted(current_opportunities - previous_opportunities)
    summary = (
        f"阵容 {current.get('squad_size')} 人，评分 {current.get('score')}；"
        f"变化章节 {len(changed)} 个，新增风险 {len(new_risks)} 项，缓解 {len(resolved_risks)} 项"
    )
    return {
        "initial": False,
        "recomputed_sections": changed,
        "changed_sections": changed,
        "new_risks": new_risks,
        "resolved_risks": resolved_risks,
        "new_opportunities": new_opportunities,
        "summary": summary,
    }


def _serialize(row: SquadDiagnostic) -> dict[str, Any]:
    return {
        "id": row.id,
        "save_id": row.fm_save_id,
        "trigger": row.trigger,
        "season": row.season,
        "game_date": row.game_date.isoformat() if isinstance(row.game_date, date) else None,
        "captured_at": iso(row.created_at),
        "fingerprint": row.fingerprint,
        "confidence": row.confidence,
        "algorithm_version": row.algorithm_version,
        "inputs": json.loads(row.inputs_json or "{}"),
        "payload": json.loads(row.payload_json or "{}"),
        "changes": json.loads(row.changes_json) if row.changes_json else None,
    }


def _latest_row(session: Session, save_id: int) -> SquadDiagnostic | None:
    return session.scalar(
        select(SquadDiagnostic)
        .where(SquadDiagnostic.fm_save_id == save_id)
        .order_by(SquadDiagnostic.created_at.desc(), SquadDiagnostic.id.desc())
        .limit(1)
    )


def capture_diagnostic(
    session: Session,
    save_id: int,
    *,
    trigger: str = "manual",
    force: bool = False,
) -> dict[str, Any]:
    """幂等捕获诊断快照；输入未变化时直接返回上一份，不写新行、不全量重算。"""
    if trigger not in TRIGGER_TYPES:
        trigger = "manual"
    inputs = _collect_inputs(session, save_id)
    fingerprint = _fingerprint(inputs)
    latest = _latest_row(session, save_id)
    if latest is not None and latest.fingerprint == fingerprint and not force:
        return {
            "created": False,
            "changed": False,
            "reason": "影响阵容的输入没有变化",
            "snapshot": _serialize(latest),
            "changes": None,
        }

    payload = _build_payload(session, save_id, inputs)
    previous_payload = json.loads(latest.payload_json) if latest is not None else None
    changes = _diff(previous_payload, payload)
    row = SquadDiagnostic(
        fm_save_id=save_id,
        trigger=trigger,
        season=payload.get("season"),
        game_date=date.fromisoformat(payload["game_date"]) if payload.get("game_date") else None,
        fingerprint=fingerprint,
        confidence=payload["confidence"],
        algorithm_version=payload["algorithm_version"],
        inputs_json=_canonical(inputs),
        payload_json=_canonical(payload),
        changes_json=_canonical(changes),
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return {
        "created": True,
        "changed": bool(changes.get("changed_sections") or changes.get("new_risks") or changes.get("resolved_risks")),
        "reason": changes.get("summary"),
        "snapshot": _serialize(row),
        "changes": changes,
    }


def latest_diagnostic(session: Session, save_id: int) -> dict[str, Any] | None:
    row = _latest_row(session, save_id)
    return _serialize(row) if row is not None else None


def diagnosis_history(session: Session, save_id: int, limit: int = 20) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(SquadDiagnostic)
        .where(SquadDiagnostic.fm_save_id == save_id)
        .order_by(SquadDiagnostic.created_at.desc(), SquadDiagnostic.id.desc())
        .limit(limit)
    )
    return [_serialize(row) for row in rows]


def diagnosis_status(session: Session, save_id: int) -> dict[str, Any]:
    """用户可见的「上次分析时间 / 数据是否变化 / 是否需要重新决策」。"""
    latest = latest_diagnostic(session, save_id)
    if latest is None:
        return {
            "save_id": save_id,
            "has_baseline": False,
            "stale": True,
            "reason": "还没有建立阵容诊断基线",
        }
    current = _collect_inputs(session, save_id)
    stale = _fingerprint(current) != latest["fingerprint"]
    transfer_count = session.scalar(
        select(func.count()).select_from(Transfer).where(Transfer.fm_save_id == save_id, Transfer.status == "completed")
    )
    return {
        "save_id": save_id,
        "has_baseline": True,
        "stale": stale,
        "reason": "阵容数据已变化，建议重新分析" if stale else "阵容数据与上次分析一致",
        "last_analyzed_at": latest["captured_at"],
        "last_trigger": latest["trigger"],
        "confidence": latest["confidence"],
        "game_date": latest["game_date"],
        "completed_transfers": int(transfer_count or 0),
        "changes": latest["changes"],
    }
