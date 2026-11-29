# V4.3.2 转会智能报告

## 1. 结论

在 V4.3.1 已有的候选池、六维评分、雷达与买卖租报价之上，补齐了「从阵容问题到引援动作」的三块能力：

| 能力 | 状态 | 实现 |
| --- | --- | --- |
| 阵容自动生成引援需求 | PASS | `services/recruitment_needs.py`、`GET /recruitment/needs` |
| 七维引援适配评分 | PASS | `services/transfer_fit.py`、`GET /transfer/fit/{instance_id}` |
| 续约 vs 出售方案 | PASS | `GET /transfer/renewal/{instance_id}` |
| 候选匹配（复用现有引擎） | PASS | `candidate_pool + player_score + search_recruitment` |
| 智能转会雷达（复用） | PASS | `services/transfer_radar.py` |
| 买入/出售/租借成本（复用） | PASS | `services/transfer_director.py` |

## 2. 引援需求（Recruitment Needs）

输入只来自真实数据：

- 位置深度表（`squad_overview.depth`）：人数、最低要求、覆盖率、替补质量 → 状态 空缺/危险/一般/拥挤；
- 合同监控：12 个月内到期且能力不低于队内中位数的球员 → 续约需求；
- 工资结构 + 出场数据：工资处于队内前 25%、出场时间低于中位数 → 评估出售。

每条需求输出：

`key / position_slot / position_name / need_type / need_label / priority / reason / evidence / source / confidence / target{age_range, ability_hint, profile, budget} / related_players / budget{state=unknown, value=null, note}`

排序：critical → high → medium → low。预算/工资上限未知时 `budget.state=unknown`，不补 0。

API：`GET /api/v1/recruitment/needs?save_id=`。

## 3. 七维引援适配评分

权重（总分为可用维度重新归一）：

| 维度 | 权重 | 数据来源 | 未知处理 |
| --- | --- | --- | --- |
| Ability Fit | 0.22 | CA / 属性评分 | 无则 unknown |
| Tactical Fit | 0.16 | 位置模板属性评分 | 无则 unknown |
| Squad Need | 0.18 | 当前阵容深度状态 | 无俱乐部/位置时 unknown |
| Financial Fit | 0.12 | 用户提供的预算、工资上限 | 未提供则 unknown + missing |
| Development Value | 0.14 | 潜力 P 与发展空间 R | 无则 unknown |
| Availability | 0.08 | 真实可用性记录；否则出场时间代理 | 无记录与出场数据时 unknown |
| Data Confidence | 0.10 | 7 个关键字段覆盖率 | 覆盖率低给出 missing 列表 |

- 总分 = Σ(可用维度 × 权重) / Σ可用权重；`coverage` 记录可用权重。
- 缺数据不按 0，也不给满分。
- 返回 `base_six_dimension` 保留原六维口径，便于对照与回归。
- 可用性代理明确标注「不是伤病状态」。

API：`GET /api/v1/transfer/fit/{instance_id}?budget=&wage_cap=`。

## 4. 续约 vs 出售方案

`GET /api/v1/transfer/renewal/{instance_id}` 输出：

- 球员合同剩余月数、年龄、CA/PA、工资、身价、估值摘要；
- 方向建议：`extend / compare_offers / sell_now / expired / insufficient_data`；
- 理由列表（年龄、合同窗口、队内中位能力、身价是否可得）；
- `renew.estimated_new_wage = null`，并说明「续约工资需在游戏内谈判」；
- `cost_difference.state = unknown`，不虚构成本差；
- 明确 `note`：只提供方向与证据，不自动报价或签约。

## 5. 保持不变的既有能力

- 雷达的「离队意愿」仍为 unsupported（数据源无该字段），不猜测。
- 市场参考价仍标记 `not_a_quote`，不与 FM27 当前身价混用。
- 报价方案仍不自动执行。

## 6. 测试

新增 `backend/tests/test_v432_transfer_intelligence.py`（6 条，PASS）：

1. 阵容短板生成需求且字段完整。
2. 无俱乐部时 needs 不可用并给出原因。
3. 七维顺序与内容；Squad Need 有值；未提供预算时 Financial Fit 为 unknown 且列出缺失。
4. 提供预算/工资上限后 Financial Fit 有值。
5. 续约方案不虚构新工资与成本差。
6. 三个 API 均可用。

## 7. 未完成 / BLOCKED

- 真实 FM27 转会窗口与真实预算：无真实环境，BLOCKED。
- 续约新工资、经纪人要求：数据源不提供，保持未知。
- 自动报价/签约：产品规则禁止，不实现。
