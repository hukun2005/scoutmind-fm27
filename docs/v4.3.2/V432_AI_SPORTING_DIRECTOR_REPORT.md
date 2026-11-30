# V4.3.2 AI 足球总监报告

## 1. 目标与结论

本阶段把 AI 足球总监从「能对话」推进到「有统一上下文、有任务隔离、有固定九段式结论」：

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| 统一 Current Club Context | PASS | `GET /api/v1/context/current` |
| A→B→A 上下文安全 | PASS（模拟） | 俱乐部/任期变化改变 `context_version`；真实 FM27 环境 BLOCKED |
| 旧任务不得覆盖新俱乐部 | PASS | `stale_context` + 发布前拦截 + 不写当前 AiReport |
| 九段式总监输出 | PASS | `GET /api/v1/director/brief` |
| 专业分析复用现有 LangGraph | PASS | 未新增空壳 Agent |
| 决策记录可复盘 | PASS（沿用 V4.3） | `decision_records` + `/decisions/*` |

## 2. 统一 Current Club Context

新增 `backend/app/services/club_context.py`：

- `identity_snapshot(session, save_id)`：`save_generation / career_spell_id / club_id / club_uid / manager_status`。
- `context_version(...)`：身份信号的 SHA-256；俱乐部、任期、存档代次或经理状态变化即变化。
- `data_versions(...)`：复用 `squad_diagnostics.collect_context_inputs` 的模块摘要，输出阵容/能力/合同/工资/可用性/市场/战术版本。
- `build(...)`：聚合存档、经理身份状态、俱乐部、联赛、赛季（7 月口径）、游戏日期及来源、最近诊断、最近同步、当前任期未采纳建议、warnings。

API：`GET /api/v1/context/current?save_id=&include_versions=true`。

缺失策略：俱乐部未确认、游戏日期回退、诊断无基线或已过期时全部写入 `warnings`，字段保持 `None`，不补 0。

## 3. Agent 任务上下文隔离

### 3.1 数据模型

迁移 `a8b9c0d1e2f3_v432_agent_task_context.py` 为 `agent_tasks` 增加：

- `club_id`、`career_spell_id`：创建时执教俱乐部与任期（软引用）。
- `context_version`：身份上下文摘要。
- `data_version`：创建时最近诊断指纹（没有基准则 NULL）。
- `manager_identity_status`：创建时经理状态。
- 索引 `ix_agent_tasks_context (fm_save_id, context_version)`。

列可空，兼容旧任务；旧任务没有版本信息时不做 stale 判定，避免误杀历史记录。

### 3.2 三处校验

1. **执行前** `validate_scope`：重新计算 `context_version`，不一致立即置 `stale_context`，不进入后续节点。
2. **恢复前** `AgentRuntime.resume`：切换俱乐部后的确认单不允许继续执行。
3. **发布前** `finalize_report`：即使执行中俱乐部变化，也只把报告写入任务历史，不写 `AiReport` / `AgentMessage`，任务状态为 `stale_context`。

新增终态 `stale_context`，事件 `task_stale_context`；API 的 SSE 终止集合同步包含该状态。

### 3.3 防止的问题

- A 俱乐部任务在 B 俱乐部切换后延迟返回 → stale，不成为 B 的最新结论。
- 旧俱乐部报告被前端当成当前建议 → 当前 AiReport 不写入，前端按状态区分历史/当前。
- 恢复旧确认单导致跨俱乐部写入 → resume 前拦截。

## 4. 九段式输出

`backend/app/services/director_brief.py` 输出固定九段：

1. 当前球队情况（俱乐部/联赛/赛季/日期/经理/阵容规模与评分/最近诊断）
2. 最重要的三个问题（阵容深度短板）
3. 最优先的三个行动（补强/合同处理，无证据时要求先补数据）
4. 转会需求（Phase 1 先由短板生成，Phase 2 接入完整需求服务）
5. 合同和财务风险（到期/工资/预算未知）
6. 值得培养的球员（至少两个观测点才展示）
7. 值得关注的市场机会（雷达快照；未扫描则明确说明）
8. 暂时不建议采取的行动（未确认俱乐部、旧诊断、身价缺失、仅凭 CA/PA、自动报价）
9. 数据可信度和缺失信息（来源、覆盖、notes）

每个 section 包含 `key/title/items/confidence/gaps`，每个 item 包含 `label/detail/evidence/confidence`。整体置信度取核心段（情况/问题/行动/合同/可信度）的最低值；俱乐部未确认时为 `none`。

API：`GET /api/v1/director/brief`。

## 5. 证据与可信度

- 结论来源写入 `evidence`：`club_context`、`squad_overview`、`squad_diagnostics`（指纹前缀）、`contract_monitoring`、`development_board`、`transfer_radar`、`data_quality`。
- 不把医疗/停赛未知当作健康；`unavailable_signals` 继续标注。
- 市场机会仅来自雷达已扫描结果；没有扫描不生成机会。

## 6. 测试

新增 `backend/tests/test_v432_context_and_fencing.py`（7 条，PASS）：

1. 上下文包含俱乐部/联赛/赛季/游戏日期/版本/诊断。
2. 俱乐部切换后 `context_version` 变化。
3. 任务绑定上下文；切换后运行得到 `stale_context`，且不写 `AiReport`。
4. 切换后 resume 被拦截。
5. 九段 key 顺序完整、size/structure 正确。
6. 无俱乐部时置信度 `none`，俱乐部显示「未确认」。
7. `/context/current` 与 `/director/brief` API 可用。

回归：`test_v43_orchestrator / test_v43_manager_career / test_v43_diagnostics / test_v43_specialists` 共 23 条 PASS。

## 7. 未完成 / BLOCKED

- 前端九段式工作台与上下文条：Phase 5 接入。
- 真实 FM27 A→B→A、真实经理切换：BLOCKED（无真实游戏环境）。
- 伤病/停赛可用性：Reader 未提供，保持未知。
- PostgreSQL 16 迁移验证：本地无 PG，交由 CI `postgres-migrations` job；本地仅验证 SQLite。
