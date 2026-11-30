# V4.3.2 阵容与发展报告

## 1. 结论

在既有阵容评分、位置深度、合同监控、工资结构与接班计划之上，新增「角色分层」与「整合风险中心」，让用户能回答三个问题：谁是主力、谁该培养/外租、风险在哪里。

| 能力 | 状态 | API |
| --- | --- | --- |
| 阵容角色分层 | PASS | `GET /squad/roles` |
| 发展计划 / 租借建议 | PASS | `GET /development/plan` |
| 合同风险中心 | PASS | 由 `/squad/risk-center` 汇总，或服务内部调用 |
| 阵容风险中心 | PASS | `GET /squad/risk-center` |
| 位置深度 / 工资 / 接班（已有） | PASS | `/squad/positions`、`/squad/contracts`、`/squad/succession` |

## 2. 角色分层（六类）

| 角色 | 判定依据 |
| --- | --- |
| 主力核心 | 同位置 CA 第一，且不低于队内中位数 |
| 重要轮换 | 同位置前二，且出场占比 ≥ 40% |
| 普通轮换 | 出场占比 ≥ 20% |
| 年轻培养 | 年龄 ≤ 21 且潜力差（PA-CA）≥ 10 |
| 边缘球员 | 出场有限且不满足培养条件 |
| 可出售 | 年龄 ≥ 30 且能力低于队内中位数 |

- 不只依赖 CA，综合位置内排名、出场时间、年龄、潜力差。
- 缺失出场时间时角色判断置信度降为 low，并写入 gaps。
- 输出每人 `role / role_label / evidence / confidence / slot_rank / minutes_share / potential_gap`。

## 3. 发展计划

- 使用 `development_board` 的多观测点趋势；没有至少两个独立观测点时 `trend_available=False`，只给优先级，不给成长率。
- 优先级：年轻且潜力差 ≥ 12 为 high；其他年轻培养为 medium；轮换/边缘为 low。
- 租借建议：年龄 ≤ 22 且出场占比 < 30% → `loan_recommended=True`，仅作方向建议。
- 明确 gaps：「没有球员满足至少两个独立观测点，成长趋势标记为待观察」。

## 4. 合同风险中心

条目与优先级：

- 合同已过期 → critical；
- 6 个月内到期 → critical；
- 12 个月内到期 → high；
- 能力不低于队内中位数且 12 个月内到期 → 提升为 critical/high；
- 工资前 25% 且出场低于中位数 → medium（评估降薪续约或出售）；
- 年龄 ≥ 31 且合同 ≤ 24 个月 → medium（避免高薪长约）。

每条输出 `priority / recommended_action / reasons / months_remaining / confidence`。

## 5. 阵容风险中心

| 类别 | 来源 | 未知处理 |
| --- | --- | --- |
| position_depth | 位置深度 空缺/危险 | — |
| contract | 合同风险中心前 5 条 | — |
| age_structure | 平均年龄 ≥ 30 | — |
| key_player_dependency | CA 前 3 占全队 ≥ 35% | — |
| availability | 伤病/停赛字段缺失 | severity=unknown |
| financial | 转会预算字段缺失 | severity=unknown |

输出 `categories[]`、`summary.by_category`、`severity_score` 与 `gaps`；未知项不当作「无风险」。

## 6. 测试

新增 `backend/tests/test_v432_squad_development.py`（5 条，PASS）：

1. 角色覆盖全部球员且 summary 一致，核心/年轻培养存在。
2. 单观测点时发展计划不给趋势。
3. 合同风险识别到期核心球员并给出 critical。
4. 风险中心包含位置/合同/可用性未知/财务未知。
5. 三个端点均可用。

## 7. 未完成 / BLOCKED

- 伤病、停赛、训练表现：数据源未提供，保持 unknown。
- 真实 FM27 阵容与真实合同谈判：BLOCKED。
- 角色阈值（40%/20%/30%）为可解释初值，后续可用真实样本校准；本轮未用真实数据调参。
