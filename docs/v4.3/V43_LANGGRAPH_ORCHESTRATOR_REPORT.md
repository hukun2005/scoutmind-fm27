# V4.3 Phase 1：LangGraph Agent Orchestrator 报告

> 任务书：《ScoutMind FM27 V4.3 LangGraph Agent 智能足球总监架构升级 + 跨赛季转会学习 + 持续阵容分析 + 执教俱乐部自动切换》§四
> 分支：`feature/v4.3-langgraph-director`（基线 `1925935`，已合并 `feature/v3.3.3-01-langgraph-runtime`）
> 工作树：`C:\Users\hukun\Desktop\FM27-v43`
> 日期：2026-11-29
> 状态口径：`PASS` / `PARTIAL` / `FAIL` / `NOT_RUN` / `BLOCKED`

---

## 0. 结论摘要

Phase 1 在**已合并的 LangGraph Runtime 上补齐**统一 State、上下文加载、证据充分性判定、交叉验证、
有限重试与置信度分级。没有重写 graph / checkpointer / approval / tool_adapter 的既有职责，
也没有新增第二套工具层。

| 任务书 §四 要求 | 实现 | 状态 |
| --- | --- | --- |
| 统一入口（用户不选 Agent） | 沿用 `/agent/tasks`；`task_type=general` 由规则/模型自行分类 | PASS |
| 识别目标 → 读取存档/俱乐部上下文 | 新增 `load_context` 节点 | PASS |
| 制定分析计划 + 选择专业 Agent | `plan` 生成 `analysis_plan` / `selected_agents`（按工具归属角色） | PASS |
| 调用真实业务工具 | 复用 `ToolAdapter` → `llm_planner.TOOL_SPECS` → `tools.py` | PASS |
| 检查证据是否充分 → 不足则补充/重新分析 | 新增 `assess_evidence` + 条件边回到 `plan`，轮数有上限 | PASS |
| 交叉验证 | 新增 `cross_validate`（失败/空结果/降级/上下文缺失/代次变化） | PASS |
| 生成最终建议 + 记录决策与证据 | `finalize_report` 注入 `orchestrator`、`final_recommendation` 与证据链 | PASS |
| State 至少包含任务书列出的 15 个字段 | 见 §2 字段表 | PASS |
| 存档/俱乐部隔离、旧任务不得覆盖新上下文 | 代次校验（原有）+ 上下文节点 + 交叉验证二次校验 | PASS |
| 中断安全恢复、失败不得伪装成功 | 既有 Checkpoint/恢复 + 明确的失败状态与错误码 | PASS |
| 结论可追溯 | `evidence[]`（上下文 + 每次工具调用摘要/状态） | PASS |

**Phase 1 总体判定：`PASS`（后端能力）**；其中「经理身份」在真实数据上仍为
`BLOCKED`（Reader 尚未提供可信经理字段，属于 Phase 5 范围），当前以 `status=unknown` 显式降级，
绝不推断。

---

## 1. 变更清单

| 文件 | 变更 |
| --- | --- |
| `backend/app/agent_runtime/state.py` | 扩展 `AgentTaskState`；新增证据/置信度常量、`AGENT_ROLES`、`TOOL_AGENT_MAP`、`agent_for_tool()`、`min_confidence()`；`Limits` 增加 `max_tool_retries`、`max_evidence_attempts` |
| `backend/app/agent_runtime/nodes.py` | 新增 `load_context`、`assess_evidence`、`cross_validate`；`plan` 输出 `analysis_plan/selected_agents/approval_required` 并支持补充轮去重；`execute_step` 增加有限重试；`finalize_report` 注入 `orchestrator` 证据块；新增置信度/证据/空结果辅助函数 |
| `backend/app/agent_runtime/graph.py` | 拓扑加入 `load_context`、`assess_evidence`、`cross_validate` 与对应条件边 |
| `backend/app/agent_runtime/events.py` | 新增事件类型：`context_loaded`、`tool_retry`、`evidence_assessed`、`cross_validated`、`supplement_requested` |
| `backend/app/agent_runtime/persistence.py` | 完成任务进度固定为 100（补充轮会重置计划，不能用当前计划完成率回退进度） |
| `backend/app/agent_runtime/runtime.py` | `RUNTIME_VERSION = "v4.3.0"` |
| `backend/app/config.py` | 新增 `agent_max_tool_retries`、`agent_max_evidence_attempts`（含启动校验） |
| `backend/tests/test_v43_orchestrator.py` | 新增 7 条 Phase 1 测试 |
| `docs/v4.3/V43_BASELINE_ARCHITECTURE_AUDIT.md` | Phase 0 审计（从误写位置迁入本工作树） |

**无数据库迁移**：Phase 1 的新字段保存在 LangGraph State 与 `agent_tasks.final_result_json` 中，
不新增列，避免为纯编排字段改动业务表结构。

---

## 2. 统一 State 字段

| 字段 | 来源 | 说明 |
| --- | --- | --- |
| `task_id` / `thread_id` / `user_id` / `save_id` / `save_generation` | 服务端 | 模型与前端不可写；代次用于失效旧任务 |
| `manager_identity` | `load_context` | 有可信证据则 `resolved`（低置信度），否则 `status=unknown` |
| `club_identity` | `load_context` | `fm_saves.user_club_id` → `Club`；缺失为 `unresolved` + warning |
| `game_date` / `game_date_source` | `load_context` | 来自快照/捕获；无可信日期时 `null`，**不使用电脑时间** |
| `task_type` / `user_goal` / `intent` | 分类 | 规则或模型识别 |
| `analysis_plan` | `plan` | 按专业 Agent 分组的步骤清单 |
| `selected_agents` | `plan` | 本次任务涉及的角色（squad/transfer/scout/tactical/financial/development） |
| `execution_plan` / `pending_steps` / `completed_steps` | `plan` | 工具级执行计划 |
| `tool_results` | `execute_step` | 真实工具返回（含失败与跳过） |
| `evidence` | `cross_validate` | 上下文 + 每次工具调用的可追溯证据 |
| `warnings` | 各节点 | 去重后的用户可读告警 |
| `confidence` / `confidence_level` | `cross_validate` → `finalize_report` | 数值分与等级；最终取计算层与编排层较低者 |
| `evidence_status` / `evidence_attempts` | `assess_evidence` | `pending/sufficient/insufficient` 与补充轮计数 |
| `supplement_requested` | `assess_evidence` | 驱动条件边 |
| `cross_validation` | `cross_validate` | 检查项、证据数量、状态 |
| `final_recommendation` | `finalize_report` | 结论摘要 + 置信度 + 证据键 + 告警 |
| `approval_required` | `plan` | 含写工具即置位；与 HITL 确认单联动 |
| `execution_status` / `error` / `final_report` | 各节点 | 状态机与失败原因 |
| `step_count` / `tool_call_count` / `retry_counts` / `deadline_epoch` | 控制 | 硬限制、重试与超时 |

---

## 3. 工作流拓扑

```text
START
  → validate_scope（用户/存档/代次校验）
  → load_context（经理/俱乐部/游戏日期 + 上下文告警）
  → classify（目标识别）
  → plan（分析计划 + 选择 Agent）
  → validate_plan
  → review_results ──有下一步──→ execute_step ─┐
     │  ↑                                        │
     │  └────────────────────────────────────────┘
     ├─ 需要确认 ──→ request_approval → apply_approved → review_results
     ├─ 全部完成 ──→ assess_evidence
     │                  ├─ 证据不足且有余额 ──→ plan（补充轮，去重已成功步骤）
     │                  └─ 充分/轮数用尽 ──→ cross_validate
     └─ 失败/取消 ──→ fail / END

cross_validate ──通过──→ finalize_report → END
               └─代次变化/错误──→ fail → END
```

条件边全部基于 State 判定，不依赖模块名或异常文本。

---

## 4. 上下文与隔离

1. **存档隔离**：`validate_scope` 校验任务属于当前用户与存档；`save_generation` 与
   `save_write_gates.generation` 不一致即 `AGENT_SCOPE_VIOLATION`；`cross_validate` 在收尾前
   再校验一次，防止执行期间切换存档导致旧结论落库。
2. **俱乐部隔离**：`club_identity` 只来自当前存档的 `fm_saves.user_club_id`；未确认时明确
   `unresolved` 并降低置信度，不根据球员所属俱乐部反推执教球队。
3. **游戏时间**：`game_date` 只取存档内可信日期；`system_clock_fallback` 时写 `null` + warning，
   避免用电脑时间记录「任职历史」。
4. **旧任务**：旧任务绑定旧代次，在新存档/新俱乐部上下文下无法通过校验，不能覆盖新结论。

---

## 5. 证据、置信度与可靠性

### 5.1 证据不足的判定

`assess_evidence` 只把**明确为空**的结果视为证据不足：计数类字段为 0，或列表类字段为空列表；
字段缺失不算 0。满足以下全部条件时触发一轮补充分析：

- 当前证据为空；且
- 补充轮数 `< agent_max_evidence_attempts`；且
- 剩余工具调用额度 `> 0`。

补充轮会跳过已成功执行过的同一（工具, 参数），避免重复查询与死循环；若补充轮没有产生新步骤，
按「证据不足」收尾而不是失败。

### 5.2 置信度规则（可审计）

基础分 1.0，按证据缺口扣分，等级阈值固定：

| 情况 | 扣分 |
| --- | --- |
| 存在失败工具 | -0.35 |
| 存在空结果 | -0.30 |
| 存在被拒绝/跳过操作 | -0.20 |
| 游戏日期回退到系统时间 | -0.10 |
| 俱乐部未确认且涉及阵容/转会 | -0.20 |
| 确定性规则规划（非 LLM） | -0.05 |

`>= 0.75` → high；`>= 0.5` → medium；`> 0` → low；否则 none。
最终等级 = `min(计算层置信度, 编排层置信度)`，任一环节证据不足都不会被另一环节抬高。

### 5.3 交叉验证检查项

- 工具失败 / 用户拒绝 / 空结果；
- 确定性降级规划；
- 俱乐部未确认但涉及阵容或转会；
- 执行期间存档代次变化（直接失败，不生成结论）；
- 每条工具结果写入 `evidence[]`，`final_report.orchestrator` 与 `final_recommendation` 均可追溯。

---

## 6. 可靠性：重试、超时、取消

| 能力 | 实现 |
| --- | --- |
| 工具重试 | 仅对 `ToolFailed` 重试，`agent_max_tool_retries`（默认 2）次；`PlanInvalid/ScopeViolation` 不重试 |
| 任务超时 | `deadline_epoch` 在每步执行前检查，超时 → `AGENT_TASK_TIMEOUT` |
| 模型超时 | 沿用既有 `agent_model_timeout_seconds` |
| 取消 | 每步与复核节点检查 `cancel_requested`，安全结束为 `cancelled` |
| 恢复 | 既有 Checkpointer + `resume`；写操作确认单一次性消费，崩溃恢复不双写 |
| 失败语义 | 所有工具失败 → `failed`；证据不足但部分成功 → `completed` + 低置信度 + 明确告警 |

**已知限制**：工具级「抢占式」超时未实现（线程内无法安全中断 SQLite 会话）。当前由任务级
deadline 与模型超时控制；工具超时仍为声明字段（`describe().timeout_seconds`），本轮标
`PARTIAL`，不声称已具备硬中断。

---

## 7. 测试结果

命令（`backend` 目录，Python 3.13）：

```powershell
python -m pytest tests/test_v43_orchestrator.py -q
python -m pytest tests/test_agent.py tests/test_sm007_sm009_agent.py tests/test_v332_director.py `
  tests/test_v332_05_transfer_director.py tests/test_v332_07_learning.py tests/test_v332_08_online_learning.py `
  tests/test_sm050_ai_tool_isolation.py tests/test_sm051_tool_schema_validation.py `
  tests/test_v333_runtime_core.py tests/test_v333_runtime_api.py tests/test_v333_runtime_checkpoint.py `
  tests/test_v333_runtime_migration.py tests/test_v333_llm_provider.py -q
```

| 测试 | 结果 |
| --- | --- |
| `test_v43_orchestrator.py`（7 条） | **7 passed** |
| 既有 Runtime 4 文件（core/api/checkpoint/migration/provider） | **passed**（单独回归 12 条） |
| AI + Runtime 回归子集（13 个文件，含新增 7 条） | **120 passed / 0 failed**（exit code 0） |

### 7.1 实跑记录

- `python -m pytest tests/test_v43_orchestrator.py -q` → `7 passed`。
- `python -m pytest tests/test_v333_runtime_core.py -q` → `12 passed`。
- `python -m pytest tests/test_v333_runtime_api.py tests/test_v333_runtime_checkpoint.py tests/test_v333_runtime_migration.py tests/test_v333_llm_provider.py -q` → `12 passed`。
- AI + Runtime 回归子集 13 个文件 → 进度条 `72 [60%]` + `48 [100%]`，共 **120 条全部通过**，进程退出码 0。

未运行：全仓库 pytest（Phase 8 统一执行）、前端构建（Phase 7）。真实模型联调、真实转会学习、
真实经理识别在本阶段标 `NOT_RUN` / `BLOCKED`。

---

## 8. 与后续阶段的边界

| 阶段 | 本阶段已预留 | Phase 2+ 需要做 |
| --- | --- | --- |
| Phase 2 专业 Agent | `selected_agents` + `analysis_plan` 的角色归属 | 真正的 6 个专业子图 + Reviewer 节点（跨 Agent 冲突检测） |
| Phase 3 市场知识 | 证据链与置信度口径 | 跨存档市场统计（中位数/P25/P75/样本量/覆盖率） |
| Phase 4 持续诊断 | 上下文与事件字段 | 诊断快照、事件触发、增量重算 |
| Phase 5 俱乐部切换 | `manager_identity`/`club_identity`/任职上下文占位 | Reader 可信经理字段、任职历史、A→B→A 切换与旧任务隔离 |
| Phase 6 决策学习 | `final_recommendation` 与证据 | 建议—采纳—结果追踪、复盘、算法版本审计 |
| Phase 7 前端 | `orchestrator` 报告块 | 工作台 10 项信息与业务化进度文案 |

**不得把当前 `manager_identity=unknown` 当作已完成经理识别**；真实环境该能力标 `BLOCKED`。
