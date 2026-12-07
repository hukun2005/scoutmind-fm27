# FEE AND CLAUSE RECOVERY — 费用与合同条款恢复

数据来自真实存档探针：`evidence/brighton_forensics.json`、`evidence/everton_forensics.json`。
代码：`backend/app/services/transfer_ledger/extractor.py`、`fm27_transfer_forensics/transfer_clause_discovery.py`。

## 1. 费用语义（V6.5 修正）

此前 `FREE_UNVERIFIED`（无卖方且费用为 0）被写成 `base_fee=0.0`，等于把“未知/未记录”
当成已知的免费转会，违反任务书“未知金额不得写 0”。本次引入 `fee_state`：

| fee_state | 判定条件 | 是否写入 `base_fee` |
|---|---|---|
| `KNOWN` | 永久转会且原始 `fee > 0` | 是（原值） |
| `UNRECORDED` | 永久转会、`fee == 0`、无卖方 | **否（NULL）** |
| `UNKNOWN` | 永久转会、`fee == 0`、有卖方 | **否（NULL）** |
| `NOT_APPLICABLE` | 租借/其他 | 否（租借费用见条款） |

只有 `transfer_type == "FREE"`（具备真实免费证据）才允许 `base_fee=0.0`；
`FREE_UNVERIFIED` 一律 NULL。对应测试：
`test_v455_global_integrity.py::test_ledger_persists_canonical_lowercase_transfer_type`（断言修正为 `is None`）
与新增 `test_verified_free_transfer_persists_zero_fee`。

## 2. 逐笔费用恢复结果（真实）

| 指标 | 布莱顿（2026-08-17） | 埃弗顿（2027-08-24） |
|---|---:|---:|
| 已完成永久转会 | 2,881 | 10,918 |
| `fee_state=KNOWN`（真实费用） | **351** | **1,203** |
| `UNRECORDED`（无卖方，未记录） | 2,498 | 8,849 |
| `UNKNOWN`（有卖方但未给价） | 32 | 866 |
| 俱乐部→俱乐部转会费用覆盖率 | **91.88%** | **58.28%** |
| 已知费用合计（基础货币原值） | 151,719,465 | 3,041,090,341 |
| 单笔最高 | 12,885,478 | 134,578,352 |

说明：

- “俱乐部→俱乐部”= 有卖方 UID 的永久转会；这是费用最有意义的分母。
- 埃弗顿覆盖率较低，是因为其滚动账本含大量低级别/青年/自由身注册；
  在“有卖方”的行里仍有 58% 明确给出金额，其余为存档未记录（`UNKNOWN`，保持 NULL）。
- **未知金额一律 NULL**；报表中的 0 只出现在 `fee_raw` 原值与“已验证免费”两类。

## 3. 费用真实性佐证

| 佐证 | 布莱顿 | 埃弗顿 |
|---|---|---|
| 交易日 vs `players.club_join_date`（±400 天） | 97/97 = **100%** | 881/897 = **98.22%** |
| `fee / transfer_value` p10–p90 | 0.095 – 0.660 | 0.086 – 0.713 |
| 中位数 | 0.314 | 0.352 |

结论：费用字段与“球员实际加盟日期”和“游戏内身价”同时自洽，**不是随机字节，也不是身价**。

## 4. 条款恢复（真实计数）

| 条款类型 | 布莱顿 | 埃弗顿 | 证据等级 |
|---|---:|---:|---|
| `APPEARANCE_FEE`（联赛出场） | 103 | 763 | VERIFIED（结构 + 阈值可读） |
| `INTERNATIONAL_APPEARANCE_FEE` | 24 | 138 | VERIFIED |
| `INSTALLMENT`（分期） | 55 | 400 | PARTIALLY_VERIFIED（总额语义未在游戏内逐笔复核） |
| `SELL_ON_PROFIT_PERCENT`（二转分成） | 33 | 216 | VERIFIED（0–100 百分比） |
| `LOAN_MONTHLY_FEE`（租借出场/未出场月费） | 36 | 274 | PARTIALLY_VERIFIED（schema 36，fmsave 文档语义） |
| `EXTRA_BONUS`（语义未校准） | 32 | 125 | UNVERIFIED（保留原值） |
| 展开的分期明细行 | 147 | 1,078 | 与 `INSTALLMENT` 同源 |

条款块解析状态：

| terms_status | 布莱顿 | 埃弗顿 |
|---|---:|---:|
| `NOT_STORED`（行内无条款块，不等于没有条款） | 3,104 | 10,673 |
| `READ_COMPLETE` | 123 | 966 |
| `CONFIRMED_NONE`（块存在且为空） | 21 | 140 |

## 5. 条款存储模型

`transfer_clauses` 表已支持：类型、金额、币种、比例、触发条件、付款日期/计划、
强制/可选、来源、置信度、验证状态、原始值、证据 JSON、`dedupe_key`。
不同条款各自成行，**不合并成一个虚假总费用**；未校准条款（`EXTRA_BONUS`）保留原值并标 `UNVERIFIED`。

## 6. 不能恢复的部分（如实声明）

- `terms_status=NOT_STORED` 的交易：存档行内没有条款块，**不能断言“没有条款”**，标为未知。
- 已结束旧窗口的逐笔费用/条款：不在当前 `transfer_man` 中，`BLOCKED_BY_SOURCE`（见
  `HISTORICAL_ACCEPTANCE_REPORT.md`）。
- 币种代码：存档未声明，保留“基础货币原值”，不猜 GBP/EUR/USD。
