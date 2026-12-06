# V6.3 FINAL AI 学习验证

日期：2026-12-07

## 1. 学习准入规则

金额学习样本必须同时满足：

1. 交易状态为 `COMPLETED`；
2. 金额已解析（非 NULL）；
3. 币种已识别（非 `CURRENCY_UNKNOWN`）；
4. 买卖双方身份可关联；
5. 可追溯到 `transfer_id` 与 `source_record_id`。

禁止：UNKNOWN 当 0、注册变更学金额、未完成报价学成交价、现实转会数据补全、LLM 猜测。

## 2. 学习事件可追溯字段

`transfer_id`、`source_record_id`、`save_scope_id`、`season_id`、`window_id`、
`amount_currency`、`amount_known`、`clause_ids`、`evidence_level`、`learning_version`。

## 3. 本次验证结果

| 项目 | 状态 | 说明 |
|---|---|---|
| 代码准入逻辑 | 已存在并受测试保护 | 未知金额/币种被排除 |
| 真实历史金额样本 | 无新增 | 历史逐笔 BLOCKED_BY_SOURCE |
| 当前窗口金额样本 | 可用（原始账本存在时） | 由现有学习桥接使用 |
| 端到端真实学习验收 | PARTIAL | 未在本次运行中产出新的可审计学习报告 |

## 4. 建议展示口径（样本不足时）

AI 报价建议必须同时展示：

- 固定费用样本数
- 条款样本数
- 租借样本数
- 金额已知样本数
- 币种一致样本数
- 真实证据引用

样本不足时明确提示"证据不足"，不伪装成精确预测。
