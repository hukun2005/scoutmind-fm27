"""FM27 构建兼容性：识别、自动验证、登记与状态描述。

设计原则（与 V4.5.7 发布要求一致）：

* 构建号只来自可靠来源（Steam 清单 / 读取器报告），格式不对就报 ``BUILD_PARSE_ERROR``，绝不猜测。
* 未登记的构建不会因为“版本号相近”被判兼容；必须由本机读取器执行 ``validate-build`` 真实验证。
* 验证通过后由读取器原子写入运行期覆盖清单（``compatibility-overlay.json``），后端再把结论
  登记进 ``reader_compatibility``；读取器与后端读同一份结论，避免“前端说支持、读取器拒绝扫描”。
* 验证失败只记录报告，绝不清空历史数据、绝不覆盖更高等级的已登记记录。
* 兼容性状态只由后端判定，前端只负责展示。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import SessionLocal
from ..models import ReaderCompatibility
from ..utils import iso
from ..datahub import live_scan

# 验证规则版本：规则变化后旧结论必须重新验证。
VALIDATION_RULES_VERSION = "1"
# 读取器写运行期覆盖清单的路径（后端与读取器必须指向同一文件）。
OVERLAY_ENV = "SCOUTMIND_COMPAT_OVERLAY"
FM27_APP_ID = "4530370"

# 兼容性状态：后端是唯一可信来源。
UNKNOWN = "UNKNOWN"
DETECTED = "DETECTED"
PENDING_VALIDATION = "PENDING_VALIDATION"
VALIDATING = "VALIDATING"
COMPATIBLE = "COMPATIBLE"
PARTIALLY_COMPATIBLE = "PARTIALLY_COMPATIBLE"
INCOMPATIBLE = "INCOMPATIBLE"
VALIDATION_FAILED = "VALIDATION_FAILED"
BLOCKED = "BLOCKED"

ACTIVE_STATES = {PENDING_VALIDATION, VALIDATING}

_STATE_LABELS = {
    UNKNOWN: "无法识别构建版本",
    DETECTED: "已识别，等待验证",
    PENDING_VALIDATION: "等待验证兼容性",
    VALIDATING: "正在验证当前游戏版本",
    COMPATIBLE: "已通过兼容性验证",
    PARTIALLY_COMPATIBLE: "部分兼容",
    INCOMPATIBLE: "暂不受支持",
    VALIDATION_FAILED: "兼容性验证未完成",
    BLOCKED: "存在安全阻塞",
}

_STATE_MESSAGES = {
    UNKNOWN: "无法确认 FM27 构建版本（Steam 清单不可读）；请确认游戏已启动。",
    DETECTED: "已识别构建 {build}，正在准备兼容性验证。",
    PENDING_VALIDATION: "已识别构建 {build}，等待自动验证兼容性。",
    VALIDATING: "正在验证构建 {build} 的兼容性，请保持游戏运行。",
    COMPATIBLE: "构建 {build} 已通过兼容性验证，可以安全同步。",
    PARTIALLY_COMPATIBLE: "构建 {build} 仅通过部分验证：{detail}；未验证的数据不会写入正式库。",
    INCOMPATIBLE: "构建 {build} 未能通过兼容性验证，已阻止同步以保护数据。",
    VALIDATION_FAILED: "构建 {build} 的兼容性验证过程异常：{detail}",
    BLOCKED: "构建 {build} 存在安全阻塞：{detail}",
}

_lock = threading.Lock()
_jobs: dict[str, dict[str, Any]] = {}
_cancel_events: dict[str, threading.Event] = {}


class BuildCompatibilityError(RuntimeError):
    """构建兼容性操作失败；消息可直接展示给用户。"""


# ---------------------------------------------------------------------------
# 构建号识别
# ---------------------------------------------------------------------------


def normalize_build(raw: Any) -> tuple[str | None, str | None]:
    """规范化构建号，返回 ``(规范值, 错误码)``。

    只接受纯数字（允许前后空格与 ``build-`` 前缀）。像 ``6000.3.18.9883062`` 这种可执行文件版本
    绝不能被误当成构建号，因此格式不匹配一律返回 ``BUILD_PARSE_ERROR``，不做“取数字拼起来”的猜测。
    """
    if raw is None:
        return None, "empty"
    text = str(raw).strip()
    if not text:
        return None, "empty"
    lowered = text.lower()
    for prefix in ("build-", "build_", "build ", "buildid=", "buildid:", "build:"):
        if lowered.startswith(prefix):
            text = text[len(prefix) :].strip()
            break
    if not re.fullmatch(r"\d{6,12}", text):
        return None, "format"
    normalized = text.lstrip("0") or "0"
    return normalized, None


# ---------------------------------------------------------------------------
# 运行期覆盖清单 / 验证报告的位置
# ---------------------------------------------------------------------------


def overlay_path() -> Path:
    """读取器写入的运行期兼容覆盖清单。"""
    configured = os.environ.get(OVERLAY_ENV)
    if configured and configured.strip():
        return Path(configured.strip())
    return settings.data_dir / "compatibility-overlay.json"


def report_path(build: str) -> Path:
    return settings.data_dir / "compatibility-reports" / f"{build}.json"


def _write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def normalize_report(payload: dict[str, Any]) -> dict[str, Any]:
    """把读取器的 camelCase 报告归一化，同时保留原始键。

    读取器用 ``ScoutMindJson`` 序列化（``overlayWritten`` / ``pluginVersion`` / ``generatedAt``），
    后端内部按 snake_case 消费；不做归一化会出现“验证通过但登记表没有记录”。
    """
    aliases = {
        "overlay_written": "overlayWritten",
        "plugin_version": "pluginVersion",
        "reader_version": "readerVersion",
        "validation_rules_version": "validationRulesVersion",
        "generated_at": "generatedAt",
        "failed_checks": "failedChecks",
        "app_id": "appId",
    }
    for snake, camel in aliases.items():
        if snake not in payload and camel in payload:
            payload[snake] = payload[camel]
    return payload


def load_report(build: str) -> dict[str, Any] | None:
    """读取最近一次验证报告（磁盘持久化，重启后仍可解释状态）。"""
    payload = _read_json(report_path(build))
    return normalize_report(payload) if payload is not None else None


def _store_report(build: str, report: dict[str, Any]) -> None:
    _write_json_atomic(report_path(build), normalize_report(report))


# ---------------------------------------------------------------------------
# 登记表查询
# ---------------------------------------------------------------------------


def _rows(db: Session, build: str) -> list[ReaderCompatibility]:
    return list(db.scalars(select(ReaderCompatibility).where(ReaderCompatibility.build_id == build)))


def _verified_row(db: Session, build: str) -> ReaderCompatibility | None:
    return next((row for row in _rows(db, build) if row.status == "verified"), None)


def _any_row(db: Session, build: str) -> ReaderCompatibility | None:
    rows = _rows(db, build)
    return next((row for row in rows if row.status == "verified"), rows[0] if rows else None)


# ---------------------------------------------------------------------------
# 状态描述
# ---------------------------------------------------------------------------


def describe(db: Session, raw_build: Any, *, report: dict[str, Any] | None = None) -> dict[str, Any]:
    """把构建号 + 登记表 + 验证报告归并为前端可展示的唯一状态。"""
    build, parse_error = normalize_build(raw_build)
    base: dict[str, Any] = {
        "build": build,
        "raw_build": None if raw_build is None else str(raw_build),
        "state": UNKNOWN,
        "label": _STATE_LABELS[UNKNOWN],
        "message": _STATE_MESSAGES[UNKNOWN],
        "can_sync": False,
        "source": "none",
        "plugin_version": None,
        "reader_version": None,
        "validation_rules_version": None,
        "last_checked_at": None,
        "capabilities": [],
        "needs_validation": False,
        "parse_error": None,
        "validation_stage": None,
    }

    if build is None:
        # 构建号缺失或格式异常：必须区分，不能都叫“未登记”。
        state = UNKNOWN
        message = (
            "未能从 Steam 清单读到 FM27 构建号；请启动游戏后再试。"
            if parse_error == "empty"
            else f"无法识别 FM27 构建版本（原始值 {str(raw_build)!r} 不是有效构建号）。"
        )
        base.update(
            {
                "state": state,
                "label": _STATE_LABELS[state],
                "message": message,
                "parse_error": parse_error,
                "source": "detection",
            }
        )
        return base

    base["parse_error"] = None
    base["raw_build"] = str(raw_build)

    job = _job_snapshot(build)
    if job and job.get("state") in {"queued", "running"}:
        base.update(
            {
                "state": VALIDATING,
                "label": _STATE_LABELS[VALIDATING],
                "message": _STATE_MESSAGES[VALIDATING].format(build=build),
                "validation_stage": job.get("stage"),
                "source": "validation",
            }
        )
        return base

    report = report or load_report(build)
    row = _any_row(db, build)
    if row is not None and row.status == "verified":
        base.update(
            {
                "state": COMPATIBLE,
                "label": _STATE_LABELS[COMPATIBLE],
                "message": _STATE_MESSAGES[COMPATIBLE].format(build=build),
                "can_sync": True,
                "source": "registry",
                "plugin_version": row.plugin_version,
                "last_checked_at": iso(row.verified_at),
                "needs_validation": False,
            }
        )
        if report:
            _apply_report_fields(base, report)
        return base

    if report:
        verdict = str(report.get("verdict") or "").lower()
        _apply_report_fields(base, report)
        if verdict == "compatible":
            # 报告说通过但登记表还没同步：不能直接放行，先要求重新登记。
            state = PENDING_VALIDATION
        elif verdict == "partially_compatible":
            state = PARTIALLY_COMPATIBLE
        elif verdict == "blocked":
            state = BLOCKED
        elif verdict == "validation_failed":
            state = VALIDATION_FAILED
        elif verdict in {"incompatible", "unsupported"}:
            state = INCOMPATIBLE
        else:
            state = PENDING_VALIDATION
        detail = _report_detail(report)
        base.update(
            {
                "state": state,
                "label": _STATE_LABELS[state],
                "message": _STATE_MESSAGES[state].format(build=build, detail=detail),
                "can_sync": False,
                "source": "validation",
                "needs_validation": state in ACTIVE_STATES,
            }
        )
        return base

    if row is not None:
        # 只有候选记录：仍需要本机真实验证。
        state = PENDING_VALIDATION
        base.update(
            {
                "state": state,
                "label": _STATE_LABELS[state],
                "message": _STATE_MESSAGES[state].format(build=build),
                "can_sync": False,
                "source": "registry",
                "plugin_version": row.plugin_version,
                "needs_validation": True,
            }
        )
        return base

    # 识别到构建，但从未验证：这是截图里的真实情况。
    state = DETECTED
    base.update(
        {
            "state": state,
            "label": _STATE_LABELS[state],
            "message": _STATE_MESSAGES[state].format(build=build),
            "can_sync": False,
            "source": "validation",
            "needs_validation": True,
        }
    )
    return base


def _apply_report_fields(target: dict[str, Any], report: dict[str, Any]) -> None:
    target["plugin_version"] = report.get("plugin_version") or target.get("plugin_version")
    target["reader_version"] = report.get("reader_version")
    target["validation_rules_version"] = report.get("validation_rules_version")
    target["last_checked_at"] = report.get("generated_at")
    target["capabilities"] = report.get("capabilities") or []


def _report_detail(report: dict[str, Any]) -> str:
    failed = report.get("failed_checks") or []
    if isinstance(failed, list) and failed:
        return "；".join(str(item) for item in failed[:3])
    return str(report.get("summary") or "没有可用细节")


# ---------------------------------------------------------------------------
# 验证任务
# ---------------------------------------------------------------------------


def _blank_job(build: str) -> dict[str, Any]:
    return {
        "build": build,
        "state": "idle",
        "stage": "空闲",
        "message": None,
        "started_at": None,
        "finished_at": None,
        "verdict": None,
        "report": None,
    }


def _job_snapshot(build: str) -> dict[str, Any] | None:
    with _lock:
        job = _jobs.get(build)
        return dict(job) if job is not None else None


def validation_status(build: str | None = None) -> dict[str, Any]:
    with _lock:
        if build:
            job = _jobs.get(build)
            return dict(job) if job else {"build": build, "state": "idle", "stage": "空闲"}
        return {"jobs": [dict(item) for item in _jobs.values()]}


def cancel_validation(build: str) -> dict[str, Any]:
    with _lock:
        event = _cancel_events.get(build)
        if event is not None:
            event.set()
        job = _jobs.get(build)
        return dict(job) if job else {"build": build, "state": "idle", "stage": "空闲"}


def start_validation(build_raw: Any) -> dict[str, Any]:
    """为构建号启动后台验证；同一构建只允许一个任务。"""
    build, error = normalize_build(build_raw)
    if build is None:
        raise BuildCompatibilityError(
            "没有可验证的构建号：请先启动 FM27，让系统读取 Steam 构建号。"
            if error == "empty"
            else f"构建号格式无效（{build_raw!r}），无法验证。"
        )

    with _lock:
        existing = _jobs.get(build)
        if existing is not None and existing["state"] in {"queued", "running"}:
            return dict(existing)
        event = threading.Event()
        _cancel_events[build] = event
        job = _blank_job(build)
        job.update({"state": "queued", "stage": "正在准备验证", "started_at": _now()})
        _jobs[build] = job

    thread = threading.Thread(
        target=_run_validation, args=(build, event), daemon=True, name=f"scoutmind-build-validation-{build}"
    )
    thread.start()
    return _job_snapshot(build) or _blank_job(build)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _set_job(build: str, **fields: Any) -> None:
    with _lock:
        job = _jobs.get(build)
        if job is not None:
            job.update(fields)


def _run_validation(build: str, event: threading.Event) -> None:
    try:
        reader = live_scan.reader_executable()
        if reader is None:
            raise BuildCompatibilityError("未找到本机读取器 ScoutMind.LiveReader.exe，请重新安装完整安装包")
        _set_job(build, state="running", stage="正在验证：识别构建与布局")

        env = os.environ.copy()
        env[OVERLAY_ENV] = str(overlay_path())
        command = [str(reader), "validate-build", "--build", build, "--json"]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                timeout=180,
                env=env,
                creationflags=0x08000000 if os.name == "nt" else 0,
            )
        except subprocess.TimeoutExpired as exc:
            raise BuildCompatibilityError("兼容性验证超过 180 秒未完成") from exc
        except OSError as exc:
            raise BuildCompatibilityError(f"无法启动读取器进行验证：{exc}") from exc

        if event.is_set():
            raise BuildCompatibilityError("验证已取消")

        payload = _last_json(_decode(completed.stdout))
        if payload is None:
            reason = _decode(completed.stderr).strip() or f"读取器退出码 {completed.returncode}"
            raise BuildCompatibilityError(f"读取器没有返回验证报告：{reason}")

        payload.setdefault("build", build)
        payload.setdefault("validation_rules_version", VALIDATION_RULES_VERSION)
        normalize_report(payload)
        _store_report(build, payload)
        verdict = str(payload.get("verdict") or "").lower()
        _set_job(
            build,
            state="done",
            stage="验证完成",
            verdict=verdict,
            report=payload,
            finished_at=_now(),
            message=payload.get("summary"),
        )
        _register_if_verified(build, payload)
    except BuildCompatibilityError as exc:
        _set_job(build, state="failed", stage="验证失败", message=str(exc), finished_at=_now())
    except Exception as exc:  # noqa: BLE001 - 后台线程必须把失败反馈给前端
        _set_job(build, state="failed", stage="验证失败", message=f"兼容性验证失败：{exc}", finished_at=_now())
    finally:
        with _lock:
            _cancel_events.pop(build, None)


def _register_if_verified(build: str, report: dict[str, Any]) -> None:
    """只有读取器真实写出覆盖清单且结论为 compatible 时才登记。"""
    verdict = str(report.get("verdict") or "").lower()
    if verdict != "compatible" or not report.get("overlay_written"):
        return
    session = SessionLocal()
    try:
        _upsert_verified(session, build, report)
    finally:
        session.close()


def _upsert_verified(session: Session, build: str, report: dict[str, Any]) -> None:
    plugin_version = str(report.get("plugin_version") or "") or None
    notes = (
        f"V4.5.7 自动验证通过（规则 {report.get('validation_rules_version') or VALIDATION_RULES_VERSION}，"
        f"读取器 {report.get('reader_version') or 'unknown'}）：{report.get('summary') or ''}"
    )[:512]
    row = session.scalar(
        select(ReaderCompatibility)
        .where(ReaderCompatibility.build_id == build)
        .order_by(ReaderCompatibility.id)
        .limit(1)
    )
    if row is None:
        session.add(
            ReaderCompatibility(
                app_id=FM27_APP_ID,
                build_id=build,
                plugin_version=plugin_version,
                status="verified",
                notes=notes,
                verified_at=datetime.now(timezone.utc).replace(tzinfo=None),
            )
        )
    elif row.status != "verified":
        row.status = "verified"
        row.plugin_version = plugin_version or row.plugin_version
        row.notes = notes
        row.verified_at = datetime.now(timezone.utc).replace(tzinfo=None)
    else:
        # 已经是 verified：不覆盖更高等级记录，只补充插件版本。
        row.plugin_version = row.plugin_version or plugin_version
    session.commit()


# ---------------------------------------------------------------------------
# 读取器输出解析
# ---------------------------------------------------------------------------


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _last_json(text: str) -> dict[str, Any] | None:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        payload = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def reset_for_tests() -> None:
    """测试用：清空任务与取消事件。"""
    with _lock:
        _jobs.clear()
        _cancel_events.clear()
