# V4.3 Phase 4：持续阵容智能报告

> 任务书：§七（持续阵容分析与自动更新）
> 分支：`feature/v4.3-langgraph-director`
> 日期：2026-11-29
> 前置：Phase 1/2/3 报告

---

## 0. 结论摘要

| 任务书要求 | 实现 | 状态 |
| --- | --- | --- |
| 首次建立基线，后续只算变化 | 输入指纹相同则**不写快照、不重算**，直接返回上一份 | PASS |
| 诊断快照（结构/覆盖/年龄/能力/合同/工资/战术/短板/机会/可信度/时间） | `squad_diagnostics` 表 + `payload.sections` | PASS |
| 数据更新后自动触发 | 导入成功后自动捕获（旁路失败不影响导入） | PASS |
| 其他触发（日期推进/战术变化/俱乐部切换/定时） | API 支持这些 `trigger` 值；尚无系统级调度器 | PARTIAL |
| 增量计算 | 按影响阵容的输入信号（俱乐部/人数/快照数/游戏日期）判定；变化时只输出差异章节/新增或缓解风险 | PASS |
| 用户可见（上次分析、是否变化、为什么变、新增风险/机会） | `GET /squad/diagnostics` 返回 `status` + `changes` | PASS |
| 真实环境事件触发验证 | 真实 Reader 事件/比赛结束/伤病数据未接入 | NOT_RUN |

**Phase 4 总体判定：`PASS`（快照、增量、导入触发、API）**；
系统级定时触发与真实游戏事件触发标 `PARTIAL` / `NOT_RUN`，不伪称已完成。

---

## 1. 数据模型与迁移

新增表 `squad_diagnostics`（迁移 `d5e6f7a8b9c0`，`down_revision=c4d5e6f7a8b9`，单一 head）：

| 列 | 说明 |
| --- | --- |
| `fm_save_id` | 存档隔离 |
| `trigger` | manual/import/game_date_change/player_growth/contract_change/transfer_window/key_player_change/objective_change/tactic_change/club_switch/scheduled |
| `season` / `game_date` | 来自存档可信日期，缺失为 NULL |
| `fingerprint` | 影响阵容的输入指纹（SHA-256） |
| `confidence` | high/medium/low |
| `algorithm_version` | `squad_overview.algorithm_version` |
| `inputs_json` | 本次参与判定的输入 |
| `payload_json` | 完整诊断 |
| `changes_json` | 与上一份的差异（首次为 initial） |

索引：`(fm_save_id, created_at)` 与 `fingerprint`。
`alembic heads` 输出唯一 head：`d5e6f7a8b9c0`。

---

## 2. 诊断内容

`build_payload` 复用现有 `analytics.squad.squad_overview`（不新增第二套分析）：

- `structure`：人数、评分、阵容构成；
- `depth`：位置深度行 + 短板；
- `age`：年龄结构；
- `ability`：六维评分组件；
- `contracts`：合同分桶与风险人数；
- `wages`：工资结构；
- `tactical_fit`：当前战术模板与前三个短板；
- `opportunities`：有内部接班/培养对象的 succession 条目；
- `risks` / `data_gaps` / `confidence` / `captured_at` / `game_date`。

没有俱乐部或阵容为空时 `confidence=low` 并写入 `data_gaps`，不生成虚假评分。

---

## 3. 增量和触发语义

```text
输入信号 = {俱乐部, 阵容快照数(本队), 游戏日期, 日期来源}
fingerprint = sha256(输入信号)

capture(trigger):
  最新快照.fingerprint == 当前指纹 且非 force
      → created=false, changed=false, 返回上一份
  否则
      → 重新构建诊断，与上一份逐 section 对比
      → 写入 changes：changed_sections / new_risks / resolved_risks / new_opportunities / summary
```

- 导入钩子位于 `ScanImporter.import_payload` 提交之后，捕获异常被吞掉并回滚诊断事务，**绝不影响导入结果**。
- 其他俱乐部的球员变化不会改变本队输入信号，因此不会产生新快照（已测试）。
- 日期推进与战术变化由调用方用对应 `trigger` 调用 `/squad/diagnostics/capture`；
  `diagnosis_status.stale=true` 会提示「阵容数据已变化，建议重新分析」。

---

## 4. API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/squad/diagnostics` | `status`（基线/是否过期/上次时间/触发/置信度/变化）+ `latest` |
| POST | `/api/v1/squad/diagnostics/capture?trigger=...&force=` | 幂等捕获 |
| GET | `/api/v1/squad/diagnostics/history?limit=` | 最近快照列表 |

---

## 5. 测试结果

```powershell
cd backend
python -m pytest tests/test_v43_diagnostics.py -q    # 5 passed
python -m pytest tests/test_v43_diagnostics.py tests/test_v421_migration_head_sync.py `
  tests/test_v332_07_migration_roundtrip.py tests/test_v332_08_migration_roundtrip.py `
  tests/test_v333_runtime_migration.py -q           # 10 passed
python -m alembic heads                              # d5e6f7a8b9c0 (head)
```

| 测试 | 覆盖 |
| --- | --- |
| `test_capture_creates_baseline_and_skips_unchanged` | 无俱乐部时空基线（low + gaps）；同指纹重复触发不写行 |
| `test_import_triggers_capture_and_reports_diff` | 导入自动生成第二条快照；`structure` 变化；status 显示最新时间与 stale=false |
| `test_unrelated_club_import_does_not_create_snapshot` | 其他俱乐部变化不触发本队快照 |
| `test_new_user_player_updates_diagnosis` | 本队新增球员 → 人数 2→3，结构章节变化 |
| `test_diagnostics_api_endpoints` | GET/POST/history 全链路 |
| 迁移测试 | 07/08 roundtrip、head_sync、runtime migration 全部通过 |

---

## 6. 真实环境口径

| 项目 | 状态 | 原因 |
| --- | --- | --- |
| 真实存档导入触发 | `PASS`（代码） / `NOT_RUN`（真实库） | 真实库未执行导入；Phase 8 用副本验证 |
| 比赛结束/伤病/关键球员离队事件 | `NOT_RUN` | Reader 未提供这些事件流 |
| 系统级定时任务 | `PARTIAL` | 只有 API 与导入触发；调度器属于部署层，未在本次实现 |
| 真实游戏日期推进 | `PARTIAL` | 依赖导入时快照日期；没有实时 FM 进程监听 |

---

## 7. 下一阶段

Phase 5 将在本阶段的 `game_date`/俱乐部上下文基础上实现经理身份、任职历史与俱乐部切换：
旧任务的诊断/结论必须绑定当时的俱乐部与任职区间，切换后不得覆盖新俱乐部结论。
