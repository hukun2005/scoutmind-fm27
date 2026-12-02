# V4.5.3 AI 市场学习报告

- 生成日期：2026-12-02
- 学习桥实现：[`backend/app/services/passive_transfer/learning_bridge.py`](../../backend/app/services/passive_transfer/learning_bridge.py)
- 既有学习引擎：[`backend/app/services/transfer_learning.py`](../../backend/app/services/transfer_learning.py)

## 1. 分层设计

| 层级 | 含义 | 是否进入学习库 |
|---|---|---|
| `REAL_FACT` | 有可靠来源与独立验证 | **可以**（需 `VERIFIED`） |
| `OBSERVED_FACT` | 直接观察到的真实数据，未独立验证 | 否 |
| `DERIVED` | 可复现的确定性计算 | 否 |
| `INFERRED` | 有依据的推断 | 否 |
| `PREDICTED` | 模型预测 | **永不回流** |
| `UNKNOWN` | 未知 | 否 |

学习桥的准入条件（全部满足才写入）：

1. `transaction_status ∈ {COMPLETED, LOANED}`；
2. `verification_status == VERIFIED`；
3. `transfer_type ∈ {permanent, loan, free}`（类型未知不能计入统计）；
4. 能按 `player_uid` 解析到本存档的 `PlayerInstance`；
5. 来源可追溯到 `global_transfer_evidence`。

写入后调用既有 `transfer_learning.process_incremental`，由原引擎负责
事件游标、俱乐部画像与市场统计；本版本不重复实现统计，也不回写事实库。

## 2. 真实数据学习结果

| 指标 | 真实结果 |
|---|---|
| 候选事件（PENDING/AGREED） | 4,476 |
| 已验证成交 | **0** |
| 写入 `transfer_history`（被动来源） | **0** |
| 学习事件（`learning_eligible=true`） | **0** |

**为什么是 0**：数据源只能提供注册链变化，没有交易类型与金额，按规则不能升级为
`COMPLETED`。这不是学习引擎故障，而是“样本不足 + 证据不足”的正确输出。

按任务书要求，样本不足时必须显示样本不足；因此界面与接口显示的是真实计数，
不会用候选事件冒充已学习交易。

## 3. 闭环路径（已实现，等待真实成交证据）

```
存档变化
  → 快照（只读）
  → fmsave 读取注册链/报价
  → GlobalTransferEventCaptureEngine（状态机 + 去重 + 双边合并）
  → REAL_FACT + VERIFIED 才允许 COMPLETED
  → learning_bridge 写入 transfer_history
  → transfer_learning.process_incremental（事件游标 + 俱乐部画像 + 市场统计）
  → 前端展示“AI 已学习交易”真实计数
```

## 4. 俱乐部画像与市场统计的现有能力

既有引擎已支持：

- 买入/卖出数量、平均年龄、位置分布、金额区间、免签比例、租借比例；
- 年龄-价格、联赛价格分布、俱乐部级别-价格关系；
- 每个统计维度带样本数量，样本不足时不生成结论。

本版本不新增统计口径，只保证“只有真实事实能进入统计”。

## 5. 未完成/受阻

| 项目 | 状态 | 原因 |
|---|---|---|
| 全球真实成交进入学习 | BLOCKED | 无已验证成交样本 |
| 交易条款学习（分期/附加/二转） | UNSUPPORTED | 存档没有历史条款数据 |
| 俱乐部谈判模式学习 | UNVERIFIED | 需要 ≥N 笔真实成交，当前为 0 |

## 6. 结论

学习分层、准入条件、幂等与存档隔离：**已实现并通过 SIMULATED 测试**。
真实市场学习：**样本为 0，未启动**，不得标记为完成。
