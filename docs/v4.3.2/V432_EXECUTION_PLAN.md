# V4.3.2 执行计划

## 总原则

- 基于 `origin/main` @ `c3efc46`（PR #43）演进，不重建重复架构。
- 每阶段独立提交；数据库/上下文协议/API 契约串行实施。
- 真实数据不伪造；无法验证的能力标记 `BLOCKED/NOT_RUN`。
- 不通过跳过测试或降低断言换绿。

## Phase 1 — AI 足球总监（P0）

1. `app/services/club_context.py`
   - `context_version(session, save_id)`：`save_id + save_generation + career_spell_id + club_id + manager_status` 的稳定摘要。
   - `build(session, save_id)`：存档、经理身份、俱乐部、联赛、赛季、游戏日期、阵容/财务/战术数据版本、最近诊断、最近同步、待处理建议、warnings。
   - `GET /context/current`。
2. AgentTask 上下文隔离
   - 迁移：`club_id / career_spell_id / context_version / data_version / manager_identity_status` + 索引。
   - 创建任务时绑定；`validate_scope`、`resume`、`finalize_report` 三处校验。
   - 新增 `stale_context` 状态；旧报告保留在 `final_result_json`，不写当前 AiReport/AgentMessage。
3. 九段式输出
   - `app/services/director_brief.py`：九段固定结构，每条带证据/置信度/缺失说明。
   - `GET /director/brief`；AI 报告附加 `director_brief`。
4. 测试：上下文版本变化 → stale；A→B→A 不污染；九段结构完整；无数据时 unknown 而非 0。

## Phase 2 — 转会智能（P0）

1. `app/services/recruitment_needs.py`：由阵容深度/年龄/合同/可用性生成需求，含位置、优先级、原因、类型、预算、年龄、来源、可信度。
2. `app/services/transfer_fit.py`：七维评分（Ability/Tactical/Squad Need/Financial/Development/Availability/Data Confidence），总分可追溯；缺数据标 unknown，不补满分。
3. 续约方案：`renewal_plan`（工资增长、年龄、未来角色、续约 vs 出售成本差）。
4. API：`GET /recruitment/needs`、`GET /transfer/fit/{instance_id}`、`GET /transfer/renewal/{instance_id}`。
5. 测试：缺位置生成需求；候选匹配含理由；未知身价不当 0；预算不足降级。

## Phase 3 — 市场知识库（P1）

1. 在现有 `market_knowledge` 回退链上补：`season_label`、`is_current_season`、`historical_reference` 明确字段。
2. 俱乐部交易习惯：复用 `transfer_learning`，输出常见年龄/位置/价格区间/出售/租借习惯。
3. 交易复盘：复用 `roi` + `transfer_strategy`，明确事实与评价分离。
4. 测试：无当前赛季样本时引用上一赛季且标年份；候选交易不当作成交。

## Phase 4 — 阵容与发展（P1）

1. `app/services/squad_development.py`：
   - 角色分层：主力核心/重要轮换/普通轮换/年轻培养/边缘/可出售（CA 不是唯一依据，结合出场、年龄、合同、位置深度）。
   - 发展：多时间点才给趋势；租借适用性；培养优先级。
   - 合同风险中心：到期、高薪低贡献、核心续约风险、价值下降、提前出售。
   - 阵容风险中心：位置缺人、年龄结构、合同、财务、可用性未知、关键球员依赖，每条带原因。
2. API：`GET /squad/roles`、`GET /squad/risk-center`、`GET /development/plan`。
3. 测试：单快照不给趋势；未知可用性不当作健康；角色分布合理。

## Phase 5 — UI/UX（P1）

1. 首页：结论优先（球队状况、三个问题、三个行动、转会机会、合同优先、AI 建议），移除无意义 KPI。
2. AI 总监工作台：九段式折叠证据；上下文条（俱乐部/经理/日期/诊断状态）。
3. 阵容/球员/转会页：需求与风险中心入口；统一空态/错误态；响应式检查 1920/1600/1366/窄窗。
4. 保持 `PlayerName`、`currency`、`PageHeader` 统一使用。
5. 验证：`npm run build`、`npx vue-tsc --noEmit`、Playwright。

## Phase 6 — 数据可信与自动修复（P0/P1）

1. `app/services/data_trust.py`：8 状态词表与旧状态映射；每个核心指标输出 `state + reason + source + coverage`。
2. `data_repair_records` 表：原始值/修复值/规则/时间/来源/可回滚。
3. 窄自动修复：仅格式/空白/重复导入等可确定问题；身份冲突、金额未知、俱乐部不确定不自动改。
4. API：`GET /data-quality/trust-v2`、`POST /data-quality/repair`（默认 dry-run）。
5. 测试：未知不当 0；冲突不自动修复；修复有审计。

## Phase 7 — 性能与数据库（P0/P1）

1. 先列现有索引与高风险查询（agent_tasks、player_snapshots、transfers、squad_diagnostics）。
2. 只补最小必要复合索引；SQLite/PostgreSQL 16 兼容；迁移可回滚。
3. 修复明确的 N+1/重复查询；前端避免重复请求与 ECharts 重绘。
4. 输出优化前后对比（可测项）。

## Phase 8 — 全系统测试与发布（P0）

1. 后端全量 pytest；前端 build + vue-tsc + Playwright；.NET Release。
2. SQLite 升级→降级→再升级；PG 16 由 CI job 验证（本地无 PG 则 NOT_RUN）。
3. 十个真实业务场景（A–J）自动化测试。
4. 12 份报告 + README/CHANGELOG/ROADMAP/数据模型/API/Reader 兼容/测试文档。
5. 推送分支并创建 PR（不合并）。
