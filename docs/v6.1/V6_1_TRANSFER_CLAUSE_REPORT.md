# V6.1 转会条款报告

## 1. 当前窗口

| 存档 | 条款记录 | 分期记录 | 含条款交易 |
| --- | ---: | ---: | ---: |
| 布莱顿 2026/27 夏 | 3,103 | 147 | 1,867 |
| 艾弗顿 2027/28 夏 | 10,994 | — | — |

条款来源：`transfer_man` 原始条款块，经 `TransferClause / TransferPaymentInstallment` 入库。

## 2. 历史窗口

| 存档/窗口 | 条款 | 原因 |
| --- | ---: | --- |
| 布莱顿 2025/26 夏 | 0 | 该窗口无 `transfer_man` 记录 |
| 布莱顿 2025/26 冬 | 0 | 同上 |
| 艾弗顿 2026/27 冬 | 14 | 8 条账本交易中解析 |

## 3. 建议追溯

`proposal_optimizer.structure_evidence.sample_evidence` 输出：

- `permanent` / `loans`：最多 5 条真实 `transfer_id / source_record_id / 日期 / 类型 / 费用`
- `clause_transfer_ids`：参与分期/强制买断比例计算的交易 ID

回归：`test_proposals_use_historical_structure_ratios` 断言样本引用非空且条款样本 ID 为 5 条。

## 4. 边界

- 注册变更没有条款，不能编造浮动/出场/进球/二转条款。
- 历史窗口条款完整度：**BLOCKED_BY_SOURCE**。
- 当前窗口条款可用于学习与建议解释。
