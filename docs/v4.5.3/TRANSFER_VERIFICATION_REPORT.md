# V4.5.3 交易验证报告

- 生成日期：2026-12-02
- 适用版本：ScoutMind FM27 V4.5.3
- 状态机实现：[`backend/app/services/passive_transfer/event_capture.py`](../../backend/app/services/passive_transfer/event_capture.py)

## 1. 状态机

统一状态：

```
RUMORED → OFFERED → NEGOTIATING → AGREED → PENDING → COMPLETED / LOANED
任意状态 → CANCELLED / REJECTED / UNKNOWN
```

规则（代码强制）：

1. 只允许**向前**变化；旧状态永久保留在 `global_transfer_event_transitions`。
2. `COMPLETED` / `LOANED` **必须**同时满足：
   - 观测 `verification_status == VERIFIED`
   - `evidence_class == REAL_FACT`
3. 不满足时：事件保持原状态，并在 `conflict_json` 记录一次“被拒绝的完成声明”，
   计数写入 `rejected_final`，绝不伪造完成。
4. 未知字段（金额、币种、类型、条款）保持 `NULL`；不允许用 0 或推测值补齐。
5. 去重键 = `存档作用域 + 球员 + 卖方 + 买方 + 日期`（刻意不含交易类型，
   避免“先未知后补齐类型”被拆成两条事件导致重复计数）。
6. 双边识别：同一事件来自不同来源族（存档链 / 页面证据 / 报价）时标记 `is_bilateral=True`，
   证据全部保留，字段冲突只记录不覆盖。

## 2. 证据分级

| 等级 | 含义 | 是否允许进入成交状态 |
|---|---|---|
| `REAL_FACT` | 有可靠来源与独立验证 | 是（且需 VERIFIED） |
| `OBSERVED_FACT` | 直接观察到的真实数据，但未独立验证 | 否 |
| `DERIVED` | 可复现的确定性计算 | 否 |
| `INFERRED` | 有依据的推断 | 否 |
| `PREDICTED` | 模型预测 | 否（永不回流事实库） |
| `UNKNOWN` | 未知 | 否 |

当前真实数据源（存档合同链）只能产出 `OBSERVED_FACT`；因此真实存档上的
`COMPLETED` 数量为 **0**，这是正确结果，不是采集失败。

## 3. 真实数据验证结果

在真实存档（2027-08-24）上：

| 项目 | 结果 |
|---|---|
| 候选事件（PENDING） | 见 `PASSIVE_SYNC_ACCEPTANCE.md` 的真实计数 |
| VERIFIED 事件 | **0** |
| 带金额事件 | **0**（数据源不提供历史金额） |
| 被拒绝的“完成声明” | 0（当前没有来源声称完成） |
| 状态转换记录 | 每个新事件 1 条（首观测） |

## 4. 不允许的升级（已用测试锁定）

`backend/tests/test_v453_passive_transfer.py` 固化了以下规则：

- `test_observed_fact_cannot_reach_completed`：`OBSERVED_FACT` 声称 `COMPLETED` → 被拒绝。
- `test_verified_real_fact_can_complete`：只有 `REAL_FACT + VERIFIED` 才升级，且旧状态保留。
- `test_forward_only_state_machine`：不允许 `AGREED → OFFERED` 回退。
- `test_repeat_scan_is_idempotent`：重复扫描不新增事件/证据/转换。
- `test_learning_bridge_skips_unknown_type`：成交类型未知的事件不进入学习库。

> 以上测试数据均为 **SIMULATED**，仅验证规则；真实采集结果以存档实测为准。

## 5. 未验证/受阻项

| 项目 | 状态 | 原因 |
|---|---|---|
| 全球已完成转会的独立验证 | BLOCKED | 存档与内存均无交易账本；页面证据只覆盖执教俱乐部且需用户翻页 |
| 转会费与条款验证 | UNSUPPORTED | 存档没有历史金额字段 |
| 租借/永久/自由转会区分 | BLOCKED | 合同链不携带交易类型 |

## 6. 结论

- 交易状态机、证据分级、去重、双边合并、拒绝伪造完成：**已实现并有测试**。
- 真实成交验证：**0 条**（数据源限制），因此 V4.5.3 不能标记 READY。
