# V4.3 Phase 2：专业 Agent 与决策复盘报告

> 任务书：§五（专业 Agent 建设）+ §二（模块化 Agent 架构）
> 分支：`feature/v4.3-langgraph-director`
> 日期：2026-11-29
> 前置：Phase 1 `V43_LANGGRAPH_ORCHESTRATOR_REPORT.md`

---

## 0. 结论摘要

| 任务书要求 | 实现 | 状态 |
| --- | --- | --- |
| Squad Analyst | `SquadAnalyst`：人数/评分/年龄/合同风险/最弱位置/深度缺口 | PASS |
| Transfer Analyst | `TransferAnalyst`：价格分位、样本量、估值区间、报价方案、预算状态 | PASS |
| Scout Agent | `ScoutAgent`：候选名单、球员画像、转会轨迹 | PASS |
| Tactical Analyst | `TacticalAnalyst`：战术模板、权重、位置深度冲突 | PASS |
| Financial Analyst | `FinancialAnalyst`：预算可用性、合同期限、工资影响、条款 | PASS |
| Development Agent | `DevelopmentAnalyst`：成长快照、月均成长、潜力判断 | PASS |
| Decision Reviewer | `DecisionReviewer`：证据可追溯、结论冲突、预算超限、历史/当前隔离、俱乐部上下文 | PASS |
| 多 Agent 协作 | 任务类型 → 协同 Agent bundle；计划阶段确定，执行阶段只分析真实结果 | PASS |

**Phase 2 总体判定：`PASS`（确定性分析层 + 复盘）**。
真实预算仍不可用（`club_financial_context` 明确返回 `available=False`），真实环境多 Agent
联调标 `NOT_RUN`；没有虚构任何球员或价格。

---

## 1. 设计决策（为什么不拆成独立服务）

任务书 §二 明确：不要求机械创建大量独立微服务，Agent 是否独立运行应由性能、安全和维护成本决定。

因此 Phase 2 采用**同进程模块化 Agent**：

1. 工具调用仍由 Phase 1 的 Runtime / `ToolAdapter` 完成，**不存在第二套数据访问**；
2. 专业 Agent 只接收已执行的 `tool_results` 与 `evidence`，做确定性归类、对比与风险检查；
3. 每个 finding 都带 `evidence` 键，指回具体工具调用，Reviewer 会校验该键是否真实存在；
4. 新增角色不会增加数据库查询次数，也不会拖慢普通页面。

这满足「所有新增 Agent 必须拥有真实业务职责和真实数据工具」：它们的输入全部来自真实工具输出，
而不是 Prompt 想象。

---

## 2. 角色与数据来源

文件：[specialists.py](file:///C:/Users/hukun/Desktop/FM27-v43/backend/app/agent_runtime/specialists.py)

| Agent | 消费的工具（计划名） | 主要输出 |
| --- | --- | --- |
| `squad` 阵容分析师 | `squad_overview`、`position_depth`、`player_evaluation` | 阵容人数、评分、平均年龄、合同风险数、最弱位置、深度缺口 |
| `transfer` 转会分析师 | `transfer_price_stats`、`transfer_valuation`、`recruitment_recommend`、`transfer_opportunities`、`simulate_transfer`、`purchase_offers`、`sale_offers`、`loan_offers`、`club_transfer_history`、`club_transfer_intelligence`、`transfer_strategy_cases`、`transfer_roi` | 样本量、中位数/P25/P75、估值区间与置信度、报价类型与最高承诺额、预算状态 |
| `scout` 球探 | `search_players`、`transfer_targets`、`player_profile`、`player_transfer_history`、`career_timeline` | 候选总数、候选姓名（最多 5）、球员位置/CA/PA/年龄、历史条数 |
| `tactical` 战术分析师 | `squad_overview`、`position_depth`、`player_profile` | 当前战术模板与最大权重、位置深度状态、球员位置适配 |
| `financial` 财务分析师 | `club_financial_context`、`transfer_contract`、`transfer_clauses`、`record_negotiation`、`negotiation_review`、`purchase_offers`、`sale_offers` | 预算可用性/原因、合同到期与剩余月数、工资影响、条款数量 |
| `development` 发展分析师 | `player_growth`、`player_forecast` | 快照数量、月均成长、潜力判断与置信度 |

缺失字段一律跳过（不写 0），并写入 `gaps`；`status` 取值 `ok / partial / unavailable`。

---

## 3. 多 Agent 协作选择

任务类型 → 协同 Agent（`TASK_AGENT_BUNDLES`）：

| 任务 | 参与 Agent |
| --- | --- |
| 阵容 / 深度 | squad、tactical（+ financial、development 用于合同与青训） |
| 引援 | squad、transfer、scout、financial |
| 估值 / 相似 / 交易复盘 | transfer、financial、scout |
| 价格统计 | transfer |
| 成长 | development、scout |
| 球员对比 | scout、squad |

选择结果写入 State 的 `selected_agents` 与 `analysis_plan`；无独立工具的角色以
「协同评审：基于其他 Agent 的真实结果」出现，不会伪造步骤。

---

## 4. Decision Reviewer

检查项（全部确定性）：

| 检查 | 触发 | 结果 |
| --- | --- | --- |
| `agents_without_data` | 某角色没有可用工具结果 | warn |
| `conflicting_values` | 两个 Agent 对同一指标给出不同值 | 冲突 |
| `unverified_evidence` | finding 的 `evidence` 不在证据链中 | **blocked**，置信度 low |
| `historical_reference_only` | 只有历史价格、没有当前报价方案 | info（历史价不能当报价） |
| `budget_exceeded` | 报价承诺额 > 已知预算 | warn，置信度 medium |
| `club_unresolved` | 执教俱乐部未确认且涉及阵容/转会 | warn |

`blocked` 时 `finalize_report` 会把置信度压到 `low`，并在告警中明确「结论仅作参考」。
Reviewer 不修改任何数字，也不允许 LLM 调整评分参数。

---

## 5. 与 Orchestrator 的集成

工作流新增一个节点：

```text
cross_validate → specialist_analysis → finalize_report
```

`specialist_analysis` 输出写入 State：

- `specialist_reports: list[{agent,label,status,tools,findings,gaps}]`
- `decision_review: {status, checks, conflicts, confidence_cap, summary}`

`finalize_report` 增加：

- `final_report.specialists`
- `final_report.decision_review`
- `final_report.orchestrator.specialists / decision_review`
- `final_recommendation.reviewer_status`

前端可直接渲染 `specialists` 与 `decision_review`，无需理解 LangGraph 节点。

---

## 6. 测试结果

```powershell
cd backend
python -m pytest tests/test_v43_specialists.py -q          # 5 passed
python -m pytest tests/test_v43_orchestrator.py tests/test_v333_runtime_core.py -q   # 19 passed
```

| 测试 | 覆盖 |
| --- | --- |
| `test_squad_task_runs_collaborating_specialists` | 阵容任务自动选中 squad/tactical/financial/development；squad 读取真实 `squad_size=2`；finding 证据键存在于证据链 |
| `test_recruitment_task_selects_cross_domain_agents` | 引援任务跨域协作（squad/transfer/scout/financial） |
| `test_reviewer_flags_budget_conflict` | 报价承诺 2000 万 > 预算 1000 万 → `budget_exceeded`，置信度上限 medium |
| `test_reviewer_blocks_evidence_outside_chain` | finding 无证据链支撑 → `blocked` + low |
| `test_missing_fields_are_not_reported_as_zero` | 缺失数据不写 0，状态 partial，gaps 保留 |
| Phase 2 回归 | 既有 Runtime core 12 条 + Phase 1 7 条全部通过 |

未运行：真实 LLM 多 Agent 联调、真实预算约束（数据源不提供预算）→ `NOT_RUN` / `BLOCKED`；
真实转会价格样本（真实存档 0 转会）→ `BLOCKED`（Phase 3 处理）。

---

## 7. 已知限制与下一阶段

1. **Tactical / Financial 的独立性**：二者部分消费其他角色的工具结果（当前数据源没有独立战术/预算工具），
   已通过 `agents_without_data` 与 `club_unresolved` 显式暴露，不伪装成独立结论。
2. **真实预算**：`club_financial_context` 固定返回不可用，预算约束只能在用户提供预算时生效。
3. **Reviewer 的跨 Agent 冲突检测**基于同一指标键；更细粒度的语义冲突留给 Phase 6 的复盘数据积累。
4. **Phase 3 入口**：市场统计（中位数/P25/P75/覆盖率/时间范围/置信度）与跨赛季回退链在 Phase 3 实现，
   当前 `TransferAnalyst` 只读取单存档工具结果，不做跨存档聚合。
