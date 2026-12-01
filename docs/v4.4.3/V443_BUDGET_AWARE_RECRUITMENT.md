# V4.4.3 有限预算智能引援

## 目标

在有限预算下，推荐“值得买 + 有现实成交可能 + 能通过条款控制现金压力”的球员。

## 输入

- 当前阵容与球员能力/潜力/位置/年龄（复用 `analytics.recruitment.search_recruitment`）；
- 当前预算（用户输入，或 `RecruitmentBudgetSnapshot` 最近一条）；
- 球员工资与身价；
- 历史成交市场知识（`market_knowledge`）；
- 俱乐部买卖画像（`club_profiles`）。

预算无法从存档读取时，必须由用户输入；未提供时 `budget_status = UNKNOWN`，不得假设 0。

## 推荐逻辑（不是按身价排序）

综合：

1. 阵容需求与位置；
2. 能力 / 潜力 / 年龄；
3. 预计固定费用（历史成交中位价优先，其次身价并标注 ESTIMATED）；
4. 预算压力（即时 + 确定未来 vs 可用预算）；
5. 交易难度（目标俱乐部画像样本 + 预算压力）；
6. 推荐结构（永久 / 分期 / 固定+奖金）。

## 输出

每个球员：

- 姓名、俱乐部、位置、年龄；
- 预计固定费用与币种、依据（`market_knowledge` / `market_value` / `unknown`）；
- 预算压力、可负担状态、交易难度；
- 推荐结构；
- 推荐理由与风险；
- 置信度（DERIVED / ESTIMATED / UNKNOWN）。

## 预算调整

用户修改预算 → 重新计算 → 新的 `RecruitmentBudgetSnapshot` 与 `RecruitmentRecommendation`（dedupe_key 含预算，旧结果保留可追溯）。

## 币种

- 没有可靠汇率来源；
- 预算币种与交易币种不一致时返回 `UNKNOWN_CURRENCY`，不强行换算；
- 货币切换只影响展示，不改变同一币种下的预算计算。

## API 与工具

- `POST /api/v1/recruitment/budget-aware`
- Agent 工具：`get_budget_aware_recommendations`、`get_player_transfer_affordability`

## 测试

- `test_budget_buckets_and_unknown_currency`
- `test_no_budget_is_unknown_not_zero`
- `test_api_status_initialize_and_budget`
