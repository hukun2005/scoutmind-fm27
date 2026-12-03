# AI 买卖双方双向学习报告

## 本版本改动

1. 账本同步完成后自动执行条款学习，并新增**买方/卖方双向画像**。
2. 双向画像直接来自真实账本交易，不要求 `PlayerInstance`：
   - 买方视角：`to_club_id`
   - 卖方视角：`from_club_id`
   - 每侧分别统计成交/租借/自由、按币种金额、平均价、年龄段、条款类型。
3. 账本入库时按 `fm_save_id + player_uid` 幂等登记 `PlayerInstance`（只写游戏原始
   UID 与姓名，不推测生日/属性），并把 `transfer_history.player_instance_id` 关联到身份。
4. 账本同步后若存在身份关联，自动调用既有 `transfer_learning.process_incremental`：
   生成逐笔学习事件、更新买卖双方画像与俱乐部关系。
5. 金额按币种分开；未知币种只计数，不并入任何币种，也不假设 EUR/USD。
   币种未知时事件金额保持空值，原始金额仅保留在 `evidence.fee_raw`。

## 真实样本结果

| 指标 | 值 |
| --- | --- |
| 已验证完成交易 | 10,659 |
| 账本交易关联球员身份 | 10,732 笔 |
| 新建球员身份 | 10,705 个（同一 UID 复用，不按姓名合并） |
| 俱乐部画像 | 2,729 |
| 含双向画像的俱乐部 | 2,729 |
| 逐笔学习事件 | 10,659（`TRANSFER_COMPLETED` / `CONFIRMED`） |
| 跳过事件 | 1,120（身份缺失或状态未完成） |
| 俱乐部关系（buyer↔seller） | 2,381（样本 ≥3 的 17 条） |
| 含金额的学习事件 | 0（存档币种 UNKNOWN，按规则不学习金额） |

## 逐笔学习闭环

```
账本记录（player_uid + 姓名）
  → 幂等注册 Player / PlayerInstance
  → transfer_history.player_instance_id
  → transfer_learning.process_incremental
  → TransferLearningEvent（去重、可信度）
  → ClubTransferProfile（买卖双方画像）
  → ClubTransferRelationship（俱乐部关系）
```

身份只来自游戏原始 UID；缺失 UID 或姓名的交易保持 `player_instance_id = NULL`，
明确跳过，不按姓名猜测身份。重复同步幂等：同一 UID 复用同一身份，事件按
`event_key` 去重。逐笔学习回写画像时保留条款学习与账本双向画像写入的键，
不会互相覆盖。

## 可信度分层

| 等级 | 用途 |
| --- | --- |
| `VERIFIED` | 字段级可验证的真实成交 |
| `PARTIALLY_VERIFIED` | 真实金额 + 存档级币种解释，或部分 UID 缺失 |
| `UNVERIFIED` | 未验证，不生成确定性结论 |
| `PREDICTED` | AI 预测，单独存储，永不并入真实统计 |

样本不足：俱乐部交易关系要求至少 3 笔样本，否则返回 `INSUFFICIENT_SAMPLE`。

## 自动学习流程

```
存档变化
  → 账本增量 upsert
  → 球员身份登记（fm_save_id + player_uid，幂等）
  → 条款学习（俱乐部条款偏好 + 分期结构）
  → 逐笔事件学习（TransferLearningEvent，按 event_key 去重）
  → 双向画像（买方/卖方，按币种分组）
  → 俱乐部关系（buyer↔seller）
  → 存档币种识别（无字段证据则 UNKNOWN）
  → 币种可用时自动金额归一化（按交易日历史汇率）
```

全程无需用户逐笔确认；重复同步幂等。

## 限制

- 球员身份只有 UID + 姓名，没有生日/属性；身份不做跨存档或同名合并；
- 存档币种未声明时，事件与画像只有交易数量、年龄段和条款类型，没有金额汇总；
- 支付结果不可用，不参与学习。
