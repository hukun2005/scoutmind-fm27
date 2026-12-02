# 转会条款取证报告

## 原则

**没有条款记录 ≠ 没有条款。** 每个条款类型都给出明确状态：

| 状态 | 含义 |
| --- | --- |
| `READ_COMPLETE` | 条款块存在且列表全部解析成功 |
| `CONFIRMED_NONE` | 来源明确说明没有该条款 |
| `TERMS_PARTIAL` | 有记录但缺少金额/比例/来源 |
| `TERMS_INACCESSIBLE` | 当前数据模型或存档没有该字段 |
| `TERMS_UNKNOWN` | 没有证据，保持未知 |

## 真实样本结果

事务级条款块状态（11,779 条交易）：

| 状态 | 数量 |
| --- | --- |
| NOT_STORED | 10,201 |
| READ_COMPLETE | 667 |
| CONFIRMED_NONE | 123 |
| INACCESSIBLE（租借行） | 788 |

条款记录 1,232 条，分期记录 1,042 条。

按任务书条款目录聚合后：

| 目录状态 | 类目数 |
| --- | --- |
| TERMS_UNKNOWN | 11 |
| TERMS_PARTIAL | 3 |
| TERMS_INACCESSIBLE | 3 |

- `TERMS_INACCESSIBLE` 对应当前模型没有字段的类目（联赛出场费、奖杯奖金、利润分成等）；
- `TERMS_UNKNOWN` 表示来源未提供，不能推断为“没有”；
- `TERMS_PARTIAL` 表示有记录但金额/验证不完整。

## 支付与触发结果

当前存档不提供条款触发、实际支付、未付金额或分期完成状态：

- `transfer_clause_outcomes` 表不存在或无记录；
- `transfer_payment_installments.paid_*` 全部为 NULL。

因此支付结果明确返回 `NOT_AVAILABLE`。AI 预测值会写入独立的学习画像，不会冒充实际支付。

## API

- `GET /api/v1/transfer-integrity/clauses`：条款覆盖报告
- `GET /api/v1/transfer-integrity/payments`：触发/支付结果可用性

## 后续可突破点

1. 若后续 FM 版本或外部数据源提供条款触发记录，可直接写入 `transfer_clause_outcomes`，现有读取路径无需改动。
2. 分期表已保留 `paid_amount / paid_date / status` 字段，可在真实数据可用时启用。
