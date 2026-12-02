# 全球统一货币审计报告

## 三种货币概念

| 概念 | 存储位置 | 本版本行为 |
| --- | --- | --- |
| 原始货币 | `transfer_history.currency` / `fee_raw` | 只读，永不改写 |
| 用户显示货币 | `currency_display_preferences` + 前端全局选择 | 一处设置，全应用同步 |
| AI 标准化货币 | `currency_conversions` | 按交易日汇率换算，带来源/日期/可信度 |

## 存档币种识别（真实结论）

FM27 存档**不声明币种**，账本 `fee_raw` 是游戏原始整数单位。真实样本中：

- 11,779 条交易的币种全部为 `UNKNOWN`；
- 自动识别 `collect_evidence` 没有强证据，状态 `UNKNOWN`、置信度 0；
- 系统未把 UNKNOWN 当成 EUR/USD。

### 人工证据：显式声明

新增接口：

```http
POST /api/v1/currency/save-currency/declare
{"currency": "GBP", "note": "我的存档使用英镑"}
```

- 写入 `save_currency_profiles`，`status=CONFIRMED`、`source=user_declared`；
- 保留此前的识别证据，便于审计与撤销；
- 后台自动识别**不会**覆盖用户声明（除非显式要求）；
- 声明只解释金额币种，不修改任何原始金额。

## 金额解释链（本版本新增）

归一化时的币种来源顺序：

1. 行内币种（字段级证据）；
2. 存档币种（仅 `CONFIRMED`/`DETECTED` 且受支持）；
3. 都没有 → 跳过，不换算。

来自存档级的币种解释会把可信度降为 `PARTIALLY_VERIFIED`，并在
`currency_conversions.evidence_json.currency_source` 中记录来源。

## 汇率与历史交易

- 基准币种：EUR；
- 支持 18 种主流货币；
- 历史换算只使用 `effective_date <= 交易日期` 的最近快照；
- 没有可靠历史汇率 → 保留原始金额，状态 `RATE_UNAVAILABLE`；
- 汇率过期仍可离线使用，但标记 `stale`；
- 全部使用 Decimal，金额量化到 0.01，汇率量化到 10 位小数。

本版本修复：当换算路径中目标是基准币种/同币种时，`rate_date` 不再错误地使用
交易日期，而是指向真正提供汇率的快照日期。

## 全局显示覆盖

前端 `frontend/src/utils/currency.ts` 已由后端驱动：

- 顶栏全局币种选择器；
- `currencyRevision` 让所有页面金额自动重算；
- 有后端 `currency_trace` 时优先使用交易日汇率；
- 无汇率显示“无法转换”，不编造数字；
- 原始金额可追溯显示。

## 游戏日期与真实日期的差异

FM 存档内交易日期可能晚于真实日期（本样本游戏日期为 2027-08-24）。历史汇率按
**交易日期**查询，因此：

- 早于最早快照的交易 → `RATE_UNAVAILABLE`，保留原始金额；
- 晚于最新快照的交易 → 使用最新可用快照，并在结果中带 `stale` 与快照日期，
  不把游戏日期当成真实汇率日期写入。

这一点在报告与 UI 中都会显示汇率日期，用户可自行判断时效性。

## 真实样本覆盖

| 指标 | 值 |
| --- | --- |
| 有金额的交易 | 10,122 |
| 币种未知 | 11,779 |
| 归一化记录 | 0（未声明币种，按规则跳过） |
| 跨币种比较 | 禁用 |

这与任务书“未识别货币不得参与跨货币金额比较”一致。
