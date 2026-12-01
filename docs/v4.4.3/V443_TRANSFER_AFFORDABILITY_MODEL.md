# V4.4.3 交易可负担性模型

## 四个预算桶

`app/services/budget_affordability.py`

| 桶 | 内容 | 是否计入“确定支出” |
|---|---|---|
| 即时压力 | 首付款、立即支付的固定费用、签字费、即时工资 | 是 |
| 确定的未来支出 | 已约定的分期付款 | 是 |
| 条件性支出 | 出场/进球/助攻/国家队奖金 | 否 |
| 潜在长期负担 | 二转分成、买断、其他未来风险 | 否 |

`committed_total = immediate + future_certain`，**不包含**条件性与潜在条款。

## 状态

| 状态 | 含义 |
|---|---|
| AFFORDABLE | 确定支出 ≤ 可用预算 |
| OVER_BUDGET | 确定支出超过可用预算（返回 `over_by`） |
| UNKNOWN_BUDGET | 没有预算数据 |
| UNKNOWN_CURRENCY | 交易币种与预算币种不同且无汇率 |

## 压力等级

- committed / available ≥ 0.9：HIGH；
- ≥ 0.6：MEDIUM；
- 其他：LOW。

## 边界

- 首付款已超预算时额外告警：即使分期也无法立即完成；
- 条件性奖金存在时提示“未触发前不应计入确定成本”；
- 未知金额保持 NULL，不按 0 处理；
- 不做跨币种换算（`ingestion/amounts.py` 同样明确不换算）。

## 测试

`test_budget_buckets_and_unknown_currency` 验证条件性奖金不计入 `committed_total`。
