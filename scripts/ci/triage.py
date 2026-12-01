#!/usr/bin/env python3
"""V4.4.6-02 CI 失败分层取证与根因分类工具。

用法：
    python scripts/ci/triage.py 46677763676            # 输出 Markdown 报告
    python scripts/ci/triage.py 46677763676 --json     # 输出 JSON
    python scripts/ci/triage.py --selftest             # 运行内置纯函数自测

设计原则（对应任务书第三节）：
* 状态分层：FAILURE / CANCELLED / TIMED_OUT / ACTION_REQUIRED 一律不算 SUCCESS；
* 必须保留 run / job / step / 日志 / commit / 根因，不允许只报告「CI 失败」；
* 只做分类与取证，不自动重跑、不修改工作流、不绕过任何门禁。

依赖：`gh` CLI（已登录）与 Python 3.10+，无第三方包。
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from typing import Any

STATUS_PENDING = {"queued", "in_progress", "waiting", "requested", "pending"}
STATUS_SUCCESS = {"success"}
STATUS_FAILURE = {"failure", "failed", "startup_failure"}
STATUS_CANCELLED = {"cancelled", "canceled"}
STATUS_TIMED_OUT = {"timed_out"}
STATUS_ACTION_REQUIRED = {"action_required"}
STATUS_SKIPPED = {"skipped", "neutral", "stale"}

CI_STATES = (
    "NOT_STARTED",
    "QUEUED",
    "IN_PROGRESS",
    "SUCCESS",
    "FAILURE",
    "CANCELLED",
    "TIMED_OUT",
    "ACTION_REQUIRED",
    "SKIPPED",
    "UNKNOWN",
)

CATEGORIES = (
    "CODE_DEFECT",
    "TEST_DEFECT",
    "ENVIRONMENT",
    "INFRASTRUCTURE",
    "DEPENDENCY",
    "MIGRATION",
    "INTEGRATION",
    "FLAKY_TEST",
    "UNKNOWN",
)

_CLASSIFY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("MIGRATION", ("alembic", "migration", "downgrade", "upgrade head", "sqlalchemy.exc.operationalerror")),
    ("DEPENDENCY", ("npm err", "eresolve", "pip", "no matching distribution", "could not resolve", "module not found")),
    ("INFRASTRUCTURE", ("runner", "no space left", "out of memory", "killed", "503", "502", "service unavailable", "connection reset by peer")),
    ("ENVIRONMENT", ("econnrefused", "connection refused", "port", "address already in use", "browser closed", "executable doesn't exist")),
    ("INTEGRATION", ("proxy", "cors", "postgres", "redis", "docker", "compose")),
    ("FLAKY_TEST", ("flaky", "timed out waiting for", "timeout 5000ms", "toBeVisible", "retrying")),
    ("TEST_DEFECT", ("expected:", "received:", "assertionerror", "strict mode violation", "locator resolved to")),
)


def normalize_status(status: str | None, conclusion: str | None = None) -> str:
    """把 GitHub 的 status/conclusion 归一为单一 CI 状态，未知一律 UNKNOWN。"""
    value = (conclusion or "").strip().lower()
    lifecycle = (status or "").strip().lower()
    if value in STATUS_SUCCESS:
        return "SUCCESS"
    if value in STATUS_FAILURE:
        return "FAILURE"
    if value in STATUS_CANCELLED:
        return "CANCELLED"
    if value in STATUS_TIMED_OUT:
        return "TIMED_OUT"
    if value in STATUS_ACTION_REQUIRED:
        return "ACTION_REQUIRED"
    if value in STATUS_SKIPPED:
        return "SKIPPED"
    if lifecycle in STATUS_PENDING:
        return "IN_PROGRESS" if lifecycle == "in_progress" else "QUEUED"
    if lifecycle == "completed":
        return "UNKNOWN"
    if lifecycle == "not_started" or not lifecycle and not value:
        return "NOT_STARTED"
    return "UNKNOWN"


def classify_failure(text: str) -> str:
    """按日志关键词给出根因分类；无法判断返回 UNKNOWN，绝不乐观归为 SUCCESS。"""
    haystack = (text or "").lower()
    if not haystack.strip():
        return "UNKNOWN"
    for category, keywords in _CLASSIFY_RULES:
        if any(keyword in haystack for keyword in keywords):
            return category
    return "CODE_DEFECT"


def extract_failed_steps(job: dict[str, Any]) -> list[dict[str, str]]:
    failed: list[dict[str, str]] = []
    for step in job.get("steps") or []:
        state = normalize_status(step.get("status"), step.get("conclusion"))
        if state in {"FAILURE", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED"}:
            failed.append({"name": str(step.get("name") or ""), "state": state})
    return failed


def build_report(run: dict[str, Any], jobs: list[dict[str, Any]], logs: str = "") -> dict[str, Any]:
    rows = []
    for job in jobs:
        state = normalize_status(job.get("status"), job.get("conclusion"))
        failed_steps = extract_failed_steps(job)
        rows.append(
            {
                "job_id": job.get("id"),
                "name": job.get("name"),
                "state": state,
                "html_url": job.get("html_url"),
                "failed_steps": failed_steps,
            }
        )
    failing = [row for row in rows if row["state"] in {"FAILURE", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED"}]
    return {
        "run_id": run.get("id"),
        "run_url": run.get("html_url"),
        "run_state": normalize_status(run.get("status"), run.get("conclusion")),
        "head_sha": run.get("head_sha"),
        "workflow": run.get("name"),
        "jobs": rows,
        "failed_jobs": failing,
        "root_cause_category": classify_failure(logs) if failing else "NONE",
        "log_excerpt": "\n".join(line for line in logs.splitlines()[-40:] if line.strip()),
    }


def _gh(args: list[str]) -> Any:
    result = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "gh 调用失败")
    return result.stdout


def fetch_report(run_id: str) -> dict[str, Any]:
    run = json.loads(_gh(["api", f"repos/{{owner}}/{{repo}}/actions/runs/{run_id}"]))
    jobs = json.loads(_gh(["api", f"repos/{{owner}}/{{repo}}/actions/runs/{run_id}/jobs"]))["jobs"]
    logs = ""
    if any(normalize_status(j.get("status"), j.get("conclusion")) in {"FAILURE", "TIMED_OUT"} for j in jobs):
        try:
            logs = _gh(["run", "view", run_id, "--log-failed"])
        except RuntimeError as error:
            logs = f"[日志不可用] {error}"
    return build_report(run, jobs, logs)


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# CI 诊断报告（Run {report['run_id']}）",
        "",
        f"- 状态：**{report['run_state']}**",
        f"- Head SHA：`{report['head_sha']}`",
        f"- Workflow：{report['workflow']}",
        f"- 根因分类：**{report['root_cause_category']}**",
        "",
        "| Job | 状态 | 失败 Step |",
        "| --- | --- | --- |",
    ]
    for job in report["jobs"]:
        steps = ", ".join(step["name"] for step in job["failed_steps"]) or "-"
        lines.append(f"| {job['name']} | {job['state']} | {steps} |")
    if report["log_excerpt"]:
        lines += ["", "## 失败日志（末尾 40 行）", "", "```text", report["log_excerpt"], "```"]
    return "\n".join(lines)


def _selftest() -> int:
    assert normalize_status("completed", "success") == "SUCCESS"
    assert normalize_status("completed", "failure") == "FAILURE"
    assert normalize_status("completed", "timed_out") == "TIMED_OUT"
    assert normalize_status("completed", "cancelled") == "CANCELLED"
    assert normalize_status("in_progress", None) == "IN_PROGRESS"
    assert normalize_status("queued", None) == "QUEUED"
    assert normalize_status(None, None) == "NOT_STARTED"
    assert normalize_status("completed", "skipped") == "SKIPPED"
    assert normalize_status("completed", "weird") == "UNKNOWN"
    assert classify_failure("npm ERR! ERESOLVE unable to resolve") == "DEPENDENCY"
    assert classify_failure("alembic upgrade head failed") == "MIGRATION"
    assert classify_failure("expect(locator).toBeVisible() failed timeout 5000ms") == "FLAKY_TEST"
    assert classify_failure("strict mode violation: getByText resolved to 2 elements") == "TEST_DEFECT"
    assert classify_failure("") == "UNKNOWN"
    job = {"id": 1, "name": "Playwright", "status": "completed", "conclusion": "failure",
           "steps": [{"name": "Run", "status": "completed", "conclusion": "failure"}]}
    report = build_report({"id": 9, "status": "completed", "conclusion": "failure",
                           "head_sha": "abc", "name": "CI"}, [job], "strict mode violation")
    assert report["failed_jobs"][0]["failed_steps"][0]["name"] == "Run"
    assert report["root_cause_category"] == "TEST_DEFECT"
    print("triage selftest: OK")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="GitHub Actions 失败分层与根因分类")
    parser.add_argument("run_id", nargs="?", help="workflow run id")
    parser.add_argument("--json", action="store_true", help="输出 JSON 而不是 Markdown")
    parser.add_argument("--selftest", action="store_true", help="运行内置自测")
    args = parser.parse_args()
    if args.selftest:
        return _selftest()
    if not args.run_id:
        parser.error("缺少 run_id（或使用 --selftest）")
    report = fetch_report(args.run_id)
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else render_markdown(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
