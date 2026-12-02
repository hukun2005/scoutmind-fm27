# AI 转会条款学习报告（AI_TRANSFER_CLAUSE_LEARNING_REPORT）

## 1. 学习输入

只读取：

- `transfer_history.verification_status = VERIFIED`
- `transfer_history.status = completed`
- 条款偏好分母只使用 `terms_status ∈ {READ_COMPLETE, CONFIRMED_NONE}`

本次输入：**10,659 笔已验证已完成交易**，涉及 **2,501 家买方俱乐部**。

## 2. 付款结构

| 指标 | 值 |
|---|---|
| 学习交易 | 10,659 |
| 含分期交易 | 382 |
| 分期比例 | 3.58% |
| 固定费用样本 | 897 |
| 平均固定费用（原始单位） | 3,232,290.39 |

注意：币种/单位未知，平均值只能作为**同单位相对比较**，不能直接当英镑/欧元报价。

## 3. 条款组合模式（真实计数）

| 组合 | 交易数 |
|---|---|
| 出场费 + 分期 | 187 |
| 出场费 | 139 |
| 无条款（CONFIRMED_NONE） | 123 |
| 出场费 + 分期 + 二转 | 78 |
| 分期 | 73 |
| 出场费 + 二转 | 63 |
| 二转 | 24 |
| 出场费 + 国家队 | 21 |
| 国家队 | 14 |

## 4. 俱乐部条款偏好

- 每家俱乐部写入 `club_transfer_profiles.stats_json["clause_learning"]`；
- 字段包括：可读条款样本数、分期率、出场费率、二转率；
- 当可读样本 < 3 时标记 `sample_warning="样本不足"`；
- 分母只统计条款可读交易，避免把 NOT_STORED 当成无条款。

## 5. 触发与支付

| 项 | 结果 |
|---|---|
| `transfer_clause_outcomes` 记录 | 0 |
| 已触发条款 | 0 |
| 已支付条款 | 0 |
| 结论 | UNAVAILABLE，不学习、不预测 |

AI **不会**把“预期触发”写回事实库，也不会用预测结果补齐支付金额。

## 6. 事实污染防护

- PARTIALLY_VERIFIED / PENDING / UNVERIFIED 不进入学习；
- 学习结果只写入俱乐部画像，不回写 `transfer_history`；
- 条款缺失状态保留在 `terms_status`，学习时作为覆盖率约束；
- 同一交易重复扫描不会重复增加样本（唯一键 + 幂等 upsert）。

## 7. 证据等级

| 输出 | 等级 |
|---|---|
| 付款结构比例 | REAL_FACT（基于已验证事实） |
| 条款组合频次 | REAL_FACT |
| 俱乐部偏好 | REAL_FACT（样本不足时降级提示） |
| 触发概率/支付预测 | 不生成（避免 PREDICTED 污染） |
