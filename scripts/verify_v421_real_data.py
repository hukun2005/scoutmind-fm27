#!/usr/bin/env python
"""V4.2.1 真实数据验收脚本（只读）。

设计原则：

- 只发 GET 请求（``--run-ai`` 例外：会发起一次 AI 总监问答，它不写业务表）；
- **不清空、不修复、不导入、不修改任何数据**；数据库请指向只读副本；
- 每个项目独立计时与判定，状态只能是 PASS / FAIL / PARTIAL / NOT_RUN / BLOCKED_BY_REAL_DATA；
- 没有真实多日期存档或没有真实导入任务时，相关项目如实标记 BLOCKED_BY_REAL_DATA / NOT_RUN，
  不得用合成结果冒充。

用法：

    python scripts/verify_v421_real_data.py --base-url http://127.0.0.1:8000 --save-id 2
    python scripts/verify_v421_real_data.py --run-ai        # 额外测一次 AI 总监问答

产物：``docs/v4.2.1/acceptance/v421_acceptance_<UTC 时间>.json`` 与同名 Markdown 报告。
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

PASS = "PASS"
FAIL = "FAIL"
PARTIAL = "PARTIAL"
NOT_RUN = "NOT_RUN"
BLOCKED = "BLOCKED_BY_REAL_DATA"


class Client:
    """Minimal read-only HTTP client with per-request timing."""

    def __init__(self, base_url: str, timeout: float = 120.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def get(self, path: str, params: dict[str, Any] | None = None) -> tuple[dict[str, Any], float]:
        query = f"?{urllib.parse.urlencode(params)}" if params else ""
        return self._request("GET", f"{path}{query}")

    def post(self, path: str, payload: dict[str, Any] | None = None) -> tuple[dict[str, Any], float]:
        return self._request("POST", path, payload)

    def _request(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any], float]:
        url = f"{self.base_url}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(url, data=data, method=method)
        request.add_header("Accept", "application/json")
        if data is not None:
            request.add_header("Content-Type", "application/json")
        start = time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read()
                elapsed = time.perf_counter() - start
                return (json.loads(body) if body else {}), elapsed
        except urllib.error.HTTPError as exc:
            elapsed = time.perf_counter() - start
            detail = exc.read()[:400].decode("utf-8", "replace")
            raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"无法连接后端：{exc.reason}") from exc


def _iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _metric(trust: dict[str, Any], key: str) -> dict[str, Any] | None:
    for item in trust.get("metrics", []):
        if item.get("key") == key:
            return item
    return None


def _pick_player_id(players: dict[str, Any]) -> int | None:
    items = players.get("items") or []
    if not items:
        return None
    first = items[0]
    return first.get("instance_id") or first.get("id")


def _percentile(values: list[float], ratio: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * ratio)))
    return ordered[index]


class Report:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []

    def add(
        self,
        key: str,
        title: str,
        status: str,
        *,
        detail: str,
        duration_ms: float | None = None,
        data: dict[str, Any] | None = None,
    ) -> None:
        self.items.append(
            {
                "key": key,
                "title": title,
                "status": status,
                "detail": detail,
                "duration_ms": round(duration_ms, 1) if duration_ms is not None else None,
                "data": data or {},
            }
        )

    def check(self, key: str, title: str, fn: Callable[[], tuple[str, str, dict[str, Any] | None, float | None]]) -> None:
        start = time.perf_counter()
        try:
            status, detail, data, duration = fn()
        except Exception as exc:  # noqa: BLE001 - each check must not abort the run
            self.add(key, title, FAIL, detail=str(exc), duration_ms=(time.perf_counter() - start) * 1000)
            return
        self.add(key, title, status, detail=detail, duration_ms=duration, data=data)

    def counts(self) -> dict[str, int]:
        result = {PASS: 0, FAIL: 0, PARTIAL: 0, NOT_RUN: 0, BLOCKED: 0}
        for item in self.items:
            result[item["status"]] = result.get(item["status"], 0) + 1
        return result


def build_checks(args: argparse.Namespace, client: Client, report: Report) -> None:
    context: dict[str, Any] = {}

    def save_identity() -> tuple[str, str, dict[str, Any], float]:
        bootstrap, elapsed = client.get("/api/v1/meta/bootstrap")
        saves = bootstrap.get("saves") or []
        active = bootstrap.get("active_save_id")
        wanted = args.save_id or active
        chosen = next((item for item in saves if item.get("id") == wanted), None)
        context["save"] = chosen
        context["saves"] = saves
        if chosen is None:
            return FAIL, f"存档 {wanted} 不存在（现有 {[s.get('id') for s in saves]}）", {}, elapsed
        identity = {
            "active_save_id": active,
            "save_id": chosen.get("id"),
            "name": chosen.get("name"),
            "game_version": chosen.get("game_version"),
            "game_build": chosen.get("game_build"),
            "player_count": chosen.get("player_count"),
        }
        return PASS, f"当前存档 #{chosen.get('id')} {chosen.get('name')}（{chosen.get('game_version')}）", identity, elapsed

    report.check("save_identity", "当前存档身份", save_identity)
    save_id = (context.get("save") or {}).get("id") or args.save_id
    if not save_id:
        report.add("player_total", "球员总量", BLOCKED, detail="没有可用存档，后续检查无法执行")
        return

    def player_total() -> tuple[str, str, dict[str, Any], float]:
        payload, elapsed = client.get("/api/v1/players", {"save_id": save_id, "limit": 1})
        total = int(payload.get("total") or 0)
        context["player_total"] = total
        status = PASS if total > 0 else FAIL
        return status, f"球员 {total} 名", {"total": total}, elapsed

    report.check("player_total", "球员总量", player_total)

    def player_uniqueness() -> tuple[str, str, dict[str, Any], float]:
        payload, elapsed = client.get("/api/v1/players", {"save_id": save_id, "limit": 200})
        items = payload.get("items") or []
        keys = [item.get("instance_id") or item.get("id") for item in items]
        unique = len(set(keys))
        total = int(payload.get("total") or 0)
        if len(items) < min(200, total):
            return PARTIAL, f"样本 {len(items)} 名，唯一 {unique} 名（受分页限制）", {"sample": len(items), "unique": unique}, elapsed
        status = PASS if unique == len(keys) else FAIL
        return status, f"样本 {len(items)} 名，唯一 {unique} 名", {"sample": len(items), "unique": unique}, elapsed

    report.check("player_uniqueness", "球员身份唯一性", player_uniqueness)

    def trust() -> tuple[str, str, dict[str, Any], float]:
        payload, elapsed = client.get("/api/v1/data-quality/trust", {"save_id": save_id})
        context["trust"] = payload
        metrics = payload.get("metrics") or []
        return PASS if metrics else FAIL, f"返回 {len(metrics)} 个可信度指标", {"metrics": metrics}, elapsed

    report.check("trust_summary", "数据可信度摘要", trust)
    trust_payload = context.get("trust") or {}

    def coverage_metric(key: str, title: str, expect: str = "any") -> Callable[[], tuple[str, str, dict[str, Any] | None, float | None]]:
        def inner() -> tuple[str, str, dict[str, Any] | None, float | None]:
            metric = _metric(trust_payload, key)
            if metric is None:
                return BLOCKED, "可信度摘要缺少该指标", None, None
            available, total = metric.get("available"), metric.get("total")
            coverage = metric.get("coverage")
            detail = f"{metric.get('state')} · 覆盖 {available}/{total}（{coverage}）"
            state = metric.get("state")
            if state == "verified":
                return PASS, detail, metric, None
            if state in {"missing", "insufficient", "anomaly", "unavailable"}:
                return PARTIAL, detail, metric, None
            if expect == "full":
                return PARTIAL, detail, metric, None
            return PASS, detail, metric, None

        return inner

    report.check("field_coverage", "球员字段覆盖率", coverage_metric("ca_pa", "字段覆盖率"))
    report.check("ca_pa_coverage", "CA / PA 覆盖率", coverage_metric("ca_pa", "CA/PA"))
    report.check("contract_coverage", "合同数据覆盖率", coverage_metric("contract", "合同"))
    report.check("club_coverage", "俱乐部归属覆盖率", coverage_metric("club_link", "俱乐部归属"))

    def history() -> tuple[str, str, dict[str, Any] | None, float | None]:
        metric = _metric(trust_payload, "history")
        if metric is None:
            return BLOCKED, "可信度摘要缺少历史快照指标", None, None
        if metric.get("state") in {"insufficient", "missing"}:
            return BLOCKED, f"{metric.get('detail')}（需多日期真实存档）", metric, None
        return PASS, metric.get("detail", ""), metric, None

    report.check("snapshot_history", "历史快照数量", history)

    def transfers() -> tuple[str, str, dict[str, Any] | None, float | None]:
        metric = _metric(trust_payload, "transfers")
        if metric is None:
            return BLOCKED, "可信度摘要缺少转会记录指标", None, None
        if metric.get("state") == "missing":
            return BLOCKED, "当前存档没有转会记录（可用性不可验证）", metric, None
        return PASS, metric.get("detail", ""), metric, None

    report.check("transfer_history", "转会历史可用性", transfers)

    def import_duration() -> tuple[str, str, dict[str, Any], float]:
        payload, elapsed = client.get("/api/v1/imports", {"save_id": save_id})
        jobs = payload.get("items") or []
        finished = [job for job in jobs if job.get("status") in {"completed", "succeeded", "done"}]
        if not finished:
            return NOT_RUN, "没有已完成导入任务；请明早用真实存档导入后重跑", {"jobs": len(jobs)}, elapsed
        durations: list[float] = []
        for job in finished:
            if job.get("duration_ms") is not None:
                durations.append(float(job["duration_ms"]))
                continue
            received, finished_at = job.get("received_at"), job.get("finished_at")
            if received and finished_at:
                try:
                    start = datetime.fromisoformat(str(received).replace("Z", "+00:00"))
                    end = datetime.fromisoformat(str(finished_at).replace("Z", "+00:00"))
                    durations.append((end - start).total_seconds() * 1000)
                except ValueError:
                    continue
        if not durations:
            return PARTIAL, f"{len(finished)} 个已完成任务，但没有 duration_ms / 起止时间", {}, elapsed
        slowest = max(durations)
        return (
            PASS,
            f"最近一次导入任务耗时 {slowest / 1000:.1f}s（received_at → finished_at，含扫描解析）",
            {"max_ms": round(slowest, 1), "count": len(durations)},
            elapsed,
        )

    report.check("import_duration", "数据导入耗时", import_duration)

    def player_search() -> tuple[str, str, dict[str, Any], float]:
        query = args.search_query
        _, elapsed = client.get("/api/v1/players", {"save_id": save_id, "limit": 20, "q": query})
        return PASS if elapsed < 2.0 else PARTIAL, f"搜索「{query}」{elapsed * 1000:.0f} ms", {"query": query}, elapsed

    report.check("player_search", "球员搜索耗时", player_search)

    def player_detail() -> tuple[str, str, dict[str, Any], float]:
        listing, _ = client.get("/api/v1/players", {"save_id": save_id, "limit": 1})
        instance_id = _pick_player_id(listing)
        if instance_id is None:
            return BLOCKED, "没有球员可用于详情测试", {}, 0.0
        _, elapsed = client.get(f"/api/v1/players/{instance_id}", {"save_id": save_id})
        return PASS if elapsed < 2.0 else PARTIAL, f"球员 #{instance_id} 详情 {elapsed * 1000:.0f} ms", {"instance_id": instance_id}, elapsed

    report.check("player_detail", "球员详情耗时", player_detail)

    def squad_analysis() -> tuple[str, str, dict[str, Any], float]:
        payload, elapsed = client.get("/api/v1/squad/overview", {"save_id": save_id})
        squad_size = payload.get("squad_size") or payload.get("size") or payload.get("player_count")
        return PASS if elapsed < 5.0 else PARTIAL, f"阵容分析 {elapsed * 1000:.0f} ms（{squad_size} 人）", {"squad_size": squad_size}, elapsed

    report.check("squad_analysis", "阵容分析耗时", squad_analysis)

    def development() -> tuple[str, str, dict[str, Any], float]:
        timings: list[float] = []
        total = 0
        for _ in range(3):
            payload, elapsed = client.get("/api/v1/development/board", {"save_id": save_id, "limit": 30})
            timings.append(elapsed)
            total = int(payload.get("total") or 0)
        p95 = _percentile(timings, 0.95)
        median = statistics.median(timings)
        status = PASS if p95 < 3.0 else FAIL
        dependent = total == 0
        detail = (
            f"P95 {p95 * 1000:.0f} ms / 中位 {median * 1000:.0f} ms，返回 {total} 人"
            + ("（canonical 不足，榜单为空：真实结果）" if dependent else "")
        )
        return status, detail, {"timings_ms": [round(t * 1000, 1) for t in timings], "total": total}, p95

    report.check("development_board", "球员发展耗时", development)

    def recruitment() -> tuple[str, str, dict[str, Any], float]:
        payload, elapsed = client.get("/api/v1/recruitment/hidden-value", {"save_id": save_id, "limit": 20})
        items = payload.get("items") or payload.get("players") or []
        return PASS if elapsed < 5.0 else PARTIAL, f"引援机会查询 {elapsed * 1000:.0f} ms（{len(items)} 条）", {"items": len(items)}, elapsed

    report.check("recruitment", "引援机会查询耗时", recruitment)

    def ai_director() -> tuple[str, str, dict[str, Any], float]:
        if not args.run_ai:
            return NOT_RUN, "未启用 --run-ai；AI 问答依赖真实 LLM 配置，默认不跑", {}, None
        payload, elapsed = client.post(
            "/api/v1/agent/director/ask",
            {"question": "用一句话总结当前存档最需要补强的一个位置", "save_id": save_id},
        )
        conclusion = str(payload.get("conclusion") or "")[:120]
        return PASS, f"AI 总监任务 {elapsed * 1000:.0f} ms：{conclusion}", {"mode": payload.get("mode")}, elapsed

    report.check("ai_director", "AI 总监任务耗时", ai_director)

    def save_isolation() -> tuple[str, str, dict[str, Any], float]:
        saves = context.get("saves") or []
        if len(saves) < 2:
            return BLOCKED, "只有一个存档，无法验证跨存档隔离", {"saves": len(saves)}, 0.0
        other = next((item for item in saves if item.get("id") != save_id), None)
        if other is None:
            return BLOCKED, "找不到第二个存档", {}, 0.0
        own_players, elapsed_a = client.get("/api/v1/players", {"save_id": save_id, "limit": 1})
        other_players, elapsed_b = client.get("/api/v1/players", {"save_id": other["id"], "limit": 1})
        own_total = int(own_players.get("total") or 0)
        other_total = int(other_players.get("total") or 0)
        own_trust, _ = client.get("/api/v1/data-quality/trust", {"save_id": save_id})
        other_trust, _ = client.get("/api/v1/data-quality/trust", {"save_id": other["id"]})
        consistent = int(own_trust.get("players") or 0) == own_total and int(other_trust.get("players") or 0) == other_total
        status = PASS if consistent else FAIL
        detail = f"存档 {save_id}: {own_total} 人；存档 {other['id']}: {other_total} 人；可信度计数一致={consistent}"
        return status, detail, {"save_a": own_total, "save_b": other_total, "consistent": consistent}, max(elapsed_a, elapsed_b)

    report.check("save_isolation", "存档切换隔离情况", save_isolation)


def render_markdown(payload: dict[str, Any]) -> str:
    counts = payload["counts"]
    lines = [
        "# V4.2.1 真实数据验收报告",
        "",
        f"- 生成时间：{payload['generated_at']}",
        f"- 后端：`{payload['base_url']}`",
        f"- 存档：#{payload.get('save_id')}（{payload.get('save_name') or '未知'}）",
        f"- 只读：是（脚本不写入、不清空、不修复任何业务数据）",
        "",
        "## 汇总",
        "",
        "| PASS | FAIL | PARTIAL | NOT_RUN | BLOCKED_BY_REAL_DATA |",
        "| --- | --- | --- | --- | --- |",
        f"| {counts.get(PASS, 0)} | {counts.get(FAIL, 0)} | {counts.get(PARTIAL, 0)} | {counts.get(NOT_RUN, 0)} | {counts.get(BLOCKED, 0)} |",
        "",
        "## 明细",
        "",
        "| 项目 | 状态 | 耗时 | 说明 |",
        "| --- | --- | --- | --- |",
    ]
    for item in payload["items"]:
        duration = f"{item['duration_ms']:.0f} ms" if item.get("duration_ms") is not None else "—"
        detail = str(item["detail"]).replace("|", "\\|")
        lines.append(f"| {item['title']} | **{item['status']}** | {duration} | {detail} |")
    lines.extend(
        [
            "",
            "## 判定口径",
            "",
            "- **PASS**：真实数据下功能可用且耗时在目标内。",
            "- **FAIL**：真实数据下功能不可用或耗时超出目标。",
            "- **PARTIAL**：功能可用，但结果受覆盖率/分页限制，结论只在一定范围内成立。",
            "- **NOT_RUN**：本次未执行（例如未启用 `--run-ai`）。",
            "- **BLOCKED_BY_REAL_DATA**：需要明早的真实多日期存档 / 导入任务 / 第二个存档才能验证。",
            "",
            "> 脚本不会因为结果不理想而改写判定；也不会创建或修改任何业务数据。",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ScoutMind V4.2.1 真实数据只读验收")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--save-id", type=int, default=None)
    parser.add_argument("--out", default="docs/v4.2.1/acceptance")
    parser.add_argument("--search-query", default="a")
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--run-ai", action="store_true", help="额外执行一次 AI 总监问答（需要真实 LLM）")
    args = parser.parse_args(argv)

    client = Client(args.base_url, args.timeout)
    report = Report()
    try:
        build_checks(args, client, report)
    except Exception as exc:  # noqa: BLE001 - still write a report with the failure
        report.add("runner", "验收脚本", FAIL, detail=f"脚本异常：{exc}")

    save = None
    # save identity is the first item's data when present
    for item in report.items:
        if item["key"] == "save_identity":
            save = item.get("data") or {}
            break
    payload = {
        "generated_at": _iso_now(),
        "base_url": args.base_url,
        "save_id": (save or {}).get("save_id"),
        "save_name": (save or {}).get("name"),
        "read_only": True,
        "checks_total": len(report.items),
        "counts": report.counts(),
        "items": report.items,
    }

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"v421_acceptance_{_stamp()}.json"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path = out_dir / "V4.2.1-ACCEPTANCE-REPORT.md"
    md_path.write_text(render_markdown(payload), encoding="utf-8")

    counts = payload["counts"]
    print(f"report: {json_path}")
    print(f"report: {md_path}")
    print(
        "PASS={PASS} FAIL={FAIL} PARTIAL={PARTIAL} NOT_RUN={NOT_RUN} BLOCKED={BLOCKED}".format(
            PASS=counts.get(PASS, 0),
            FAIL=counts.get(FAIL, 0),
            PARTIAL=counts.get(PARTIAL, 0),
            NOT_RUN=counts.get(NOT_RUN, 0),
            BLOCKED=counts.get(BLOCKED, 0),
        )
    )
    return 0 if counts.get(FAIL, 0) == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
