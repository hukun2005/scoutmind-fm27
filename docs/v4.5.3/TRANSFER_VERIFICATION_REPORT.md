# 转会验证报告（TRANSFER_VERIFICATION_REPORT）

## 1. 验证等级与规则

| 等级 | 条件 |
|---|---|
| VERIFIED | kind∈{2,3} 且 status=20；球员 UID、买方俱乐部、卖方俱乐部（或明确无卖方）、交易日期全部可解析 |
| PARTIALLY_VERIFIED | 已完成但球员/俱乐部/日期有缺失；或 status=19（PENDING） |
| UNVERIFIED | 状态码未验证（15/16/2/8/3/0/10/18 等）或行类型不可读 |

代码：`app/services/transfer_ledger/evidence_validator.py`。

## 2. 本次真实验证结果

| 项 | 数量 |
|---|---|
| 原始行 | 21,608 |
| 入账交易 | 11,779 |
| 已完成（status=20） | 11,706 |
| 待生效（status=19） | 73 |
| VERIFIED | 10,659 |
| PARTIALLY_VERIFIED | 1,120 |
| UNVERIFIED（入账） | 0 |
| 可进入 AI 学习 | 10,659 |

## 3. 部分验证原因

| 原因 | 数量 |
|---|---|
| 球员选择子未解析到 UID | 1,047 |
| 状态 19：未来/待生效交易 | 73 |
| 买方 team_id 未解析到俱乐部 UID | 12 |

这些记录**不会**被自动升级为 CONFIRMED，也不进入价格模型与条款偏好统计。

## 4. 事实污染防护

- `transfer_history.verification_status` 与 `learning_eligible` 是事实库门禁；
- `transfer_learning` 只读取 `VERIFIED + completed`；
- PENDING / PARTIAL 记录保留原始证据，但 `learning_eligible=False`；
- 条款触发结果未出现时，`transfer_clause_outcomes` 为空，而不是写入预测值；
- 分期逐期金额未验证时保持 NULL，不做除法推导。

## 5. 真实可复核样本

| 球员 | 交易 | 日期 | 类型 | 费用 | 条款 | 验证 |
|---|---|---|---|---|---|---|
| Charlie Cresswell | 图卢兹 → 雷恩 | 2024-11-30 | 永久 | 19,328,218 | 5 条出场/国家队条款 | VERIFIED |
| Omar Marmoush | 曼城 → 热刺 | 2025-01-01 | 永久 | 20,000,000 | 分期 3 期/12 月 | VERIFIED |
| João Marcelo | 高士路 → 帕尔梅拉斯 | 2027-01-14 | 租借 | NULL | INACCESSIBLE | VERIFIED |
| Maximilian Hennig | 拜仁 → 霍芬海姆 | 2027-02-01 | 租借 | NULL | INACCESSIBLE | VERIFIED |
| Mike Brunt | 无 → 埃弗顿 | 2027-03-24 | 自由 | 0 | NOT_STORED | VERIFIED |
| （埃弗顿某笔） | 纽卡斯尔 → 埃弗顿 | 2027-03-24 | 永久 | 170,726 | NOT_STORED | PARTIALLY（球员 UID 未解析） |

## 6. 未通过的验收项

- 已触发条款样本：存档未提供 → **缺少样本**，未伪造；
- 支付记录：存档未提供 → **UNAVAILABLE**；
- 运行时内存交叉验证：无验证偏移 → **BLOCKED**。

## 7. 复现

```powershell
backend\.venv\Scripts\python.exe scripts\v453r1_ledger_acceptance.py --save "<存档>"
```

`artifacts/v4.5.3-r1/ledger_acceptance.json` 中 `first_sync.coverage.transfers` 为本报告数据。
