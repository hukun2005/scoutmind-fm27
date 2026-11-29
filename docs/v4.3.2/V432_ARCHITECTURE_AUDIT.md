# V4.3.2 架构审计

审计基线：`origin/main` @ `c3efc46`（PR #43 合并后）。本文件只记录当前代码事实与缺口，不代表任务书描述全部缺失。

## 1. 仓库与 CI

| 项目 | 事实 | 证据 |
| --- | --- | --- |
| 当前分支 | `feature/v4.3.2`，基于 `origin/main` 新建，工作区干净 | `git status` |
| PR 状态 | #43 已合并；#42 内容已随 #43 进入 main，未再机械合并 | git log |
| 迁移 head | `f7a8b9c0d1e2`（V4.3 decision_records） | `backend/alembic/versions/` |
| 后端测试 | 973 collected（V4.3.1 基线），CI backend 约 33 分钟 | V4.3.1 验收记录 |
| 前端测试 | Playwright 153 条，构建 + vue-tsc 通过 | `frontend/` |
| .NET | `ScoutMind.sln` Release 构建可用 | `ScoutMind.sln` |

## 2. Backend

### 2.1 Agent Runtime（LangGraph）

- 图拓扑：`validate_scope → load_context → classify → plan → validate_plan → execute_step → review_results → assess_evidence → cross_validate → specialist_analysis → finalize_report`，另有 `request_approval / apply_approved / fail`。
- State 已包含 `save_generation / manager_identity / career_spell / club_identity / game_date / context_warnings / evidence / confidence / specialist_reports / decision_review`（`app/agent_runtime/state.py`）。
- `load_context` 从当前存档解析经理、俱乐部、游戏日期；缺失时写 warning，不伪造（`nodes.py` L112-L176）。
- `finalize_report` 在俱乐部区间变化时只追加 warning 并把置信度降为 low，**仍会写入 AiReport / AgentMessage 并标记 completed**（`nodes.py` L886-L958）。
- `AgentTask` 表字段：`fm_save_id / save_generation / status / progress / final_result_json / error_* / provider_id ...`，**没有** `club_id / career_spell_id / context_version / data_version / manager_identity`（`models.py` L890-L926）。
- 状态机：`queued/running/waiting_approval/paused/completed/failed/cancelled`，**没有 `stale_context`**（`state.py` L15-L25）。
- 结论：任务级上下文隔离不完整；A 俱乐部任务切到 B 后可能以 completed 写入当前报告。

### 2.2 经理与俱乐部上下文

- `manager_career.py`：`resolve_manager_identity / sync_career / manager_identity_state / current_spell / career_history / spell_is_current`；五状态 `VERIFIED/PENDING_CONFIRMATION/CHANGED/UNAVAILABLE/CONFLICT`。
- `manager_career_spells` 表保存任期区间、`club_id/club_uid`、证据、`is_current`。
- `squad_diagnostics.py`：`squad-diagnostics-2`，模块指纹（squad/ability/contracts/wages/availability/market/tactics）、`affected_modules/affected_sections`、`capture_diagnostic / latest_diagnostic / diagnosis_status`。
- **缺口**：没有统一的 Current Club Context 聚合对象（存档/经理/俱乐部/联赛/赛季/游戏日期/数据版本/最近诊断/最近同步/待处理建议），Agent、首页、诊断各自解析。

### 2.3 转会与市场

- `analytics/recruitment.py`：位置模板 + **六维**评分（ability/potential/fit/form/value/room），缺失维度不补 0；候选池、隐藏价值、对比、候选名单。
- `analytics/recruitment_recommend.py`：在六维上加硬过滤与用户权重。
- `services/transfer_director.py`：买入/出售/租借报价、合同/条款/估值、谈判记录与复盘。
- `services/transfer_radar.py`：机会扫描、`_squad_need`、提醒与事件。
- `services/market_knowledge.py`：当前赛季 → 同存档历史 → 跨存档回退；中位数/P25/P75、样本量、覆盖率、时间范围、`not_a_quote`。
- `services/transfer_learning.py` / `transfer_strategy.py` / `analytics/club_intelligence.py`：俱乐部交易习惯、策略案例、ROI。
- **缺口**：
  - 没有「根据当前阵容自动生成 Recruitment Needs」的稳定输出（位置/优先级/原因/类型/预算/年龄/来源/可信度）。
  - 没有七维引援适配评分（Ability Fit / Tactical Fit / Squad Need / Financial Fit / Development Value / Availability / Data Confidence）。
  - 续约（renew）只有合同监控，没有「续约 vs 出售」成本方案。

### 2.4 数据质量与可信度

- `analytics/trust.py`：7 状态 `verified/computed/rule/missing/insufficient/anomaly/unavailable`，按指标输出覆盖率、来源、限制。
- `quality/rules.py`、`quality/dedup.py`、`quality/review.py`：规则目录、canonical 去重与人工审核、治理总览。
- **缺口**：任务书要求的 8 状态（Verified/Observed/Calculated/Estimated/Inferred/Unknown/Conflict/Stale）未统一；没有自动修复审计表（原始值/修复值/规则/时间/来源/可回滚）。

## 3. Frontend

- Vue 3 + TS + Element Plus + ECharts + Pinia + Vue Router；`src/styles/tokens.css` 已定义 Premium Light tokens，`element.css` 覆盖组件外观。
- 公共组件：`PageHeader.vue`、`PlayerName.vue`、`GlobalSearch.vue`、`EChart.vue`；`utils/currency.ts` 支持 EUR/GBP/USD/CNY/JPY 与汇率过期提示。
- 页面：`DashboardView`、`DirectorView`、`SquadView`、`TransfersView`、`PlayersView`、`PlayerDetailView`、`SettingsView` 等。
- **缺口**：AI 总监页没有九段式结论/证据折叠结构；首页仍以概览卡片为主；没有「引援需求 / 阵容风险中心 / 合同风险中心」的新信息架构；部分页面空态/错误态不统一。

## 4. Reader / Desktop

- `live-reader` C# 只读读取；`desktop-agent`/`desktop-shell` 承载连接与桌面能力。
- 经理身份依赖真实证据；伤病/停赛字段未提供；真实 FM27 经理、A/B/A、转会验证 **BLOCKED**（无真实游戏环境）。
- **缺口**：性能与断线恢复需在现有只读边界内复核，不新增未验证偏移。

## 5. 重复实现与无调用代码检查

| 检查项 | 结论 |
| --- | --- |
| 姓名显示 | 已有统一 `PlayerName.vue`，但部分页面仍直接拼接 `full_name` |
| 货币格式化 | 已有 `utils/currency.ts`，后端 `transfer_director.save_currency` 独立实现，属合理分层 |
| 阵容诊断 | 统一在 `squad_diagnostics` + `analytics/squad`，未见第二套 |
| 转会分析 | `recruitment` / `transfer_radar` / `transfer_director` 职责不同，允许并存；新增需求不得复制评分逻辑 |
| 数据可信 | `analytics/trust` 与 Agent 置信度是不同层次，需在 API 输出中明确映射 |

## 6. 结论

V4.3.2 应以「补齐上下文隔离与产品闭环」为主，而不是重建已存在的评分/诊断/市场能力：

1. **Critical/P0**：AgentTask 上下文字段 + `stale_context` + 发布前拦截；统一 Current Club Context。
2. **P0**：九段式 AI 总监 brief；阵容自动引援需求；七维适配评分。
3. **P1**：角色分层与风险中心；可信度 8 状态映射与修复审计；UI 信息架构。
4. **P1**：索引与查询优化，先审计现有索引；全量测试与发布报告。
