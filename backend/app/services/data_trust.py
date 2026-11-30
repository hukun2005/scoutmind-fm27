"""V4.3.2 Phase 6：数据可信度 8 状态与可回滚的窄范围自动修复。

8 状态：Verified / Observed / Calculated / Estimated / Inferred / Unknown / Conflict / Stale。
旧版 ``analytics/trust`` 的 7 状态保留（兼容前端与历史报告），本模块负责映射与补充语境状态。

自动修复只处理「事实确定」的格式问题：
* 文本首尾空白；
* 空字符串归一为 NULL。

身份冲突、金额未知、俱乐部不确定、日期相互矛盾等问题只报告，不自动修改。
所有实际修改都写入 ``data_repair_records``，支持单条回滚；回滚前校验当前值仍等于修复值。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Club, DataRepairRecord, Player, PlayerInstance, PlayerSnapshot
from ..utils import iso, utcnow
from . import club_context, squad_diagnostics
from ..analytics.trust import data_trust_summary

ALGORITHM_VERSION = "data-trust-2"

TRUST_STATES: dict[str, str] = {
    "verified": "来自权威来源且通过校验",
    "observed": "直接观测到但尚未完成交叉校验",
    "calculated": "由确定性计算得到，可复现",
    "estimated": "基于有限样本或模型估算，有误差范围",
    "inferred": "由规则推断，缺少直接字段",
    "unknown": "缺失或不足，不能给出结论",
    "conflict": "多个来源互相矛盾，需人工确认",
    "stale": "数据曾经可信，但已落后于当前存档状态",
}

LEGACY_TO_V2: dict[str, str] = {
    "verified": "verified",
    "computed": "calculated",
    "rule": "inferred",
    "estimated": "estimated",
    "missing": "unknown",
    "insufficient": "unknown",
    "anomaly": "conflict",
    "unavailable": "unknown",
}

_SEVERITY = {
    "conflict": 7,
    "stale": 6,
    "unknown": 5,
    "estimated": 4,
    "inferred": 3,
    "observed": 2,
    "calculated": 2,
    "verified": 1,
}


def _state(state: Any) -> str:
    text = str(state or "unknown")
    return LEGACY_TO_V2.get(text, text if text in TRUST_STATES else "unknown")


def trust_v2(session: Session, save_id: int) -> dict[str, Any]:
    """8 状态可信度视图；保留旧字段作为 ``legacy_state``。"""
    summary = data_trust_summary(session, save_id)
    context = club_context.build(session, save_id, include_versions=False)
    diagnosis = squad_diagnostics.diagnosis_status(session, save_id)
    metrics = []
    for metric in summary.get("metrics") or []:
        mapped = _state(metric.get("state"))
        metrics.append(
            {
                **metric,
                "legacy_state": metric.get("state"),
                "state_v2": mapped,
                "reason": metric.get("detail"),
            }
        )
    identity_state = _state(
        {
            "VERIFIED": "verified",
            "PENDING_CONFIRMATION": "inferred",
            "CHANGED": "stale",
            "UNAVAILABLE": "unknown",
            "CONFLICT": "conflict",
        }.get(str((context.get("manager") or {}).get("identity_state") or ""), "unknown")
    )
    metrics.append(
        {
            "key": "manager_identity",
            "label": "经理身份",
            "state": identity_state,
            "legacy_state": (context.get("manager") or {}).get("identity_state"),
            "state_v2": identity_state,
            "available": None,
            "total": None,
            "source": "manager_career",
            "reason": "；".join(context.get("manager", {}).get("blocked_reasons") or []) or "身份状态机",
            "detail": "涉及经理归因的结论必须使用已验证身份。",
        }
    )
    diagnosis_state = "unknown"
    if diagnosis.get("has_baseline"):
        diagnosis_state = "stale" if diagnosis.get("stale") else "calculated"
    metrics.append(
        {
            "key": "squad_diagnostics",
            "label": "阵容诊断基线",
            "state": diagnosis_state,
            "legacy_state": "computed" if diagnosis.get("has_baseline") else "missing",
            "state_v2": diagnosis_state,
            "available": None,
            "total": None,
            "source": "squad_diagnostics",
            "reason": str(diagnosis.get("reason") or ""),
            "detail": "基线过期时，阵容结论标记为 stale。",
        }
    )
    conflicts = [metric["key"] for metric in metrics if metric["state_v2"] == "conflict"]
    worst = max(metrics, key=lambda metric: _SEVERITY.get(metric["state_v2"], 0)) if metrics else None
    return {
        "save_id": save_id,
        "algorithm_version": ALGORITHM_VERSION,
        "states": TRUST_STATES,
        "legacy_mapping": LEGACY_TO_V2,
        "metrics": metrics,
        "overall_state": worst["state_v2"] if worst else "unknown",
        "conflicts": conflicts,
        "warnings": list(summary.get("notes") or []) + list(context.get("warnings") or []),
        "generated_at": iso(utcnow()),
        "note": "未知与冲突不会自动修复；只有格式类问题进入修复候选。",
    }


# -- 自动修复（窄范围） -------------------------------------------------------------------------


def _candidate_id(table: str, target_id: int, field: str) -> str:
    return f"{table}:{target_id}:{field}"


def repair_preview(session: Session, save_id: int) -> dict[str, Any]:
    """列出可安全修复的格式问题；只读预览，不改数据。"""
    items: list[dict[str, Any]] = []
    # Player 是跨存档的稳定身份，必须通过 PlayerInstance 归属到当前存档；
    # 这里只做首尾空白归一，不改变姓名内容与身份匹配。
    players = session.scalars(
        select(Player)
        .join(PlayerInstance, PlayerInstance.player_id == Player.id)
        .where(PlayerInstance.fm_save_id == save_id)
        .distinct()
    ).all()
    for player in players:
        name = player.full_name or ""
        stripped = name.strip()
        if stripped and stripped != name:
            items.append(
                {
                    "candidate_id": _candidate_id("players", player.id, "full_name"),
                    "target_table": "players",
                    "target_id": player.id,
                    "field": "full_name",
                    "old_value": name,
                    "new_value": stripped,
                    "rule_code": "trim_text",
                    "reason": "姓名首尾存在空白，去除后不影响身份匹配",
                }
            )
        elif not stripped:
            items.append(
                {
                    "candidate_id": _candidate_id("players", player.id, "full_name"),
                    "target_table": "players",
                    "target_id": player.id,
                    "field": "full_name",
                    "old_value": name,
                    "new_value": None,
                    "rule_code": "blocked_empty_name",
                    "reason": "姓名为空，无法自动确定真值，需人工处理",
                    "blocked": True,
                }
            )
    for club in session.scalars(select(Club).where(Club.fm_save_id == save_id)).all():
        name = club.name or ""
        stripped = name.strip()
        if stripped and stripped != name:
            items.append(
                {
                    "candidate_id": _candidate_id("clubs", club.id, "name"),
                    "target_table": "clubs",
                    "target_id": club.id,
                    "field": "name",
                    "old_value": name,
                    "new_value": stripped,
                    "rule_code": "trim_text",
                    "reason": "俱乐部名称首尾存在空白",
                }
            )
    for snapshot in session.scalars(
        select(PlayerSnapshot)
        .join(PlayerInstance, PlayerInstance.id == PlayerSnapshot.player_instance_id)
        .where(PlayerInstance.fm_save_id == save_id, PlayerSnapshot.position == "")
        .limit(200)
    ).all():
        items.append(
            {
                "candidate_id": _candidate_id("player_snapshots", snapshot.id, "position"),
                "target_table": "player_snapshots",
                "target_id": snapshot.id,
                "field": "position",
                "old_value": "",
                "new_value": None,
                "rule_code": "empty_to_null",
                "reason": "位置为空字符串，归一为 NULL 以区分「未知」",
            }
        )
    return {
        "save_id": save_id,
        "items": items,
        "fixable": [item for item in items if not item.get("blocked")],
        "blocked": [item for item in items if item.get("blocked")],
        "algorithm_version": ALGORITHM_VERSION,
        "generated_at": iso(utcnow()),
        "note": "默认 dry-run；只有显式 apply 才会写入，并生成审计记录。",
    }


def _apply_value(session: Session, item: dict[str, Any]) -> None:
    table, target_id, field = item["target_table"], item["target_id"], item["field"]
    model = {"players": Player, "clubs": Club, "player_snapshots": PlayerSnapshot}[table]
    row = session.get(model, target_id)
    if row is None:
        raise ValueError(f"{table} {target_id} 不存在")
    setattr(row, field, item["new_value"])


def apply_repairs(
    session: Session, save_id: int, candidate_ids: list[str] | None = None, *, actor: str | None = None
) -> dict[str, Any]:
    """应用可安全修复项并写入审计；被阻断项永不自动应用。"""
    preview = repair_preview(session, save_id)
    allowed = {item["candidate_id"]: item for item in preview["fixable"]}
    requested = list(allowed) if not candidate_ids else [key for key in candidate_ids if key in allowed]
    applied: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for key in requested:
        item = allowed[key]
        _apply_value(session, item)
        record = DataRepairRecord(
            fm_save_id=save_id,
            target_table=item["target_table"],
            target_id=item["target_id"],
            field=item["field"],
            old_value=item["old_value"],
            new_value=item["new_value"],
            rule_code=item["rule_code"],
            reason=item["reason"],
            status="applied",
            actor=actor,
        )
        session.add(record)
        applied.append({**item, "record": record})
    for key in candidate_ids or []:
        if key not in allowed:
            skipped.append({"candidate_id": key, "reason": "不在可修复列表（可能已修复或被阻断）"})
    session.commit()
    return {
        "save_id": save_id,
        "applied": [
            {key: value for key, value in item.items() if key != "record"} | {"record_id": item["record"].id}
            for item in applied
        ],
        "skipped": skipped,
        "algorithm_version": ALGORITHM_VERSION,
        "applied_at": iso(utcnow()),
    }


def repair_history(session: Session, save_id: int, *, limit: int = 50) -> dict[str, Any]:
    rows = session.scalars(
        select(DataRepairRecord)
        .where(DataRepairRecord.fm_save_id == save_id)
        .order_by(DataRepairRecord.created_at.desc())
        .limit(limit)
    ).all()
    return {
        "save_id": save_id,
        "items": [
            {
                "id": row.id,
                "target_table": row.target_table,
                "target_id": row.target_id,
                "field": row.field,
                "old_value": row.old_value,
                "new_value": row.new_value,
                "rule_code": row.rule_code,
                "reason": row.reason,
                "status": row.status,
                "actor": row.actor,
                "created_at": iso(row.created_at) if row.created_at else None,
                "reverted_at": iso(row.reverted_at) if row.reverted_at else None,
            }
            for row in rows
        ],
        "total": len(rows),
    }


def revert_repair(session: Session, save_id: int, record_id: int) -> dict[str, Any]:
    """回滚一条修复；若当前值已被再次修改则拒绝覆盖。"""
    record = session.get(DataRepairRecord, record_id)
    if record is None or record.fm_save_id != save_id:
        raise ValueError("修复记录不存在")
    if record.status != "applied":
        raise ValueError("该修复记录已回滚或不可回滚")
    table, target_id, field = record.target_table, record.target_id, record.field
    model = {"players": Player, "clubs": Club, "player_snapshots": PlayerSnapshot}.get(table)
    if model is None:
        raise ValueError("不支持的修复目标")
    row = session.get(model, target_id)
    if row is None:
        raise ValueError("原始记录已不存在，无法回滚")
    current = getattr(row, field)
    if current != record.new_value:
        raise ValueError("当前值已被再次修改，拒绝回滚以免覆盖新数据")
    setattr(row, field, record.old_value)
    record.status = "reverted"
    record.reverted_at = utcnow()
    session.commit()
    return {"record_id": record.id, "status": record.status, "reverted_at": iso(record.reverted_at)}
