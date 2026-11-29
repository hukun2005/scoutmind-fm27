# V4.3 Phase 7：前端 AI 总监工作台整合报告

> 实施分支：`feature/v4.3-langgraph-director`
> 前端入口：`AgentView.vue` → `AgentTaskPanel.vue`（复用既有任务面板，不新建工作台页面）
> 验证：`vue-tsc --noEmit` 通过；`npm run build` 通过。

---

## 1. 任务书要求与落地方式

| 任务书要求 | 落地实现 |
| --- | --- |
| 复用 `AgentTaskPanel` | 在原面板内扩展「导演视图」，不复制任务创建/审批/取消逻辑。 |
| 展示 orchestrator | 显示置信度、证据状态、当前俱乐部、经理任期（含「已结束」标记）、编排层 warning。 |
| 展示 specialists | 逐个列出专业 Agent 的中文名称、状态（完成/部分数据/无数据/已阻断）与首条数据缺口。 |
| 展示 decision_review | 显示复盘状态、冲突数量与置信度上限。 |
| 展示 diagnostics status | 新增 `GET /squad/diagnostics` 客户端，在任务面板显示「上次分析时间 / 数据是否变化」。 |
| 不伪造 | 所有值直接来自后端现有响应；缺失值显示 `—`/「未建立」，不在前端补 0 或推断经理姓名。 |

---

## 2. 具体改动

### 2.1 类型

`frontend/src/types/agentTask.ts`

* 新增 `CareerSpellSummary`（经理任期）、`OrchestratorSpecialist`、`DecisionReviewSummary`、`OrchestratorReport`；
* `AgentTaskReport` 增加可选 `orchestrator` 字段，兼容旧任务（无该字段时不渲染）。

### 2.2 API 客户端

新增 `frontend/src/api/squadDiagnostics.ts`

* `getSquadDiagnostics()` → `GET /squad/diagnostics`，返回 `status`（`has_baseline/stale/reason/last_analyzed_at/...`）与最新快照。

### 2.3 面板

`frontend/src/components/AgentTaskPanel.vue`

* 计算属性：`orchestrator / specialists / decisionReview / orchestratorWarnings / clubLabel / spellLabel`；
* `diagnosis` 状态在挂载与切换存档时加载，失败静默（不阻塞任务面板）；
* 新增「导演视图」区块（`data-testid="agent-task-orchestrator"`）与诊断行（`data-testid="agent-task-diagnosis"`）；
* 状态中文映射：置信度 low/medium/high，证据 pending/sufficient/insufficient，Agent ok/partial/unavailable/blocked，复盘 ok/warn/blocked；
* 旧任务没有 `orchestrator` 时整体隐藏，不出现空白区块。

---

## 3. 验证结果

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 依赖安装 | `npm install` | 成功（110 packages） |
| 类型检查 | `npx vue-tsc --noEmit` | **通过** |
| 生产构建 | `npm run build` | **通过**（12.70s） |
| 浏览器 E2E | — | **NOT_RUN**：本阶段未启动后端与浏览器；留待 Phase 8 全量验收统一执行。 |

---

## 4. 已知边界

* 面板只展示任务报告中已有的编排结果，不新增前端分析逻辑；后端未返回 `orchestrator` 的历史任务保持原样。
* 诊断状态行是只读展示，触发重算仍由导入/API 决定，前端不自动写库。
* 未接入 Phase 6 的决策采纳/结果按钮：工作台当前以「查看建议与复盘」为主，采纳与结果记录通过 `/decisions` API 完成，避免在前端伪造结果。
