# V6.0.1 AI 真实推荐最终报告

- 验收时间：2026-12-06（本地）
- 主验收存档：`hu kun-布莱顿.fm`（新存档，2026-07-13）
- 对照存档：`hu kun-埃弗顿.fm`（已有 11,779 条账本、10,659 条学习准入）
- 状态口径：PASS / PARTIAL / FAIL / BLOCKED / NOT_RUN

## 1. 推荐链路是否真的使用历史样本

确定性计算链：

```
真实账本 Transfer → TransferLearningEvent → ClubTransferProfile
→ learning_adjustment(sample_size, multiplier 0.85–1.15)
→ 报价/出售/租借方案
```

- 学习事件只接受 `VERIFIED + completed`；`PENDING` 明确跳过。
- 估值使用真实成交中位数/分位数；LLM 只解释，不参与金额计算。
- 没有样本时 `learning_adjustment` 返回 `applied=false`、`sample_size`、明确 `basis`，不生成倍数。

## 2. 请求级追踪（本次新增）

`/api/v1/transfer-director/player/{id}/(purchase|sale|loan)-offers` 与工作台租借端点现在返回：

| 字段 | 含义 |
| --- | --- |
| `request_id` | `rec-<uuid>`，每次推荐唯一 |
| `request.save_id` / `instance_id` / `direction` / `requested_at` | 请求上下文 |
| `basis` | 基础身价、估值来源、缺失字段、算法版本 |
| `learning_adjustment` | 样本量、置信度、club_id、倍数、回退原因 |
| `strategy_adjustment` | 历史策略调整与原因 |
| 学习事件 | `transfer_id` + `source_record_id` 可回溯到原始交易 |

回归测试：`test_v332_05_radar_strategy.py` 断言 request_id 与 request 元信息。

## 3. 布莱顿存档结果

| 场景 | 结果 | 证据 |
| --- | --- | --- |
| 买入推荐 | 样本不足，明确回退 | 39 条记录全部 PENDING，`learning_eligible=0`，学习事件 0 |
| 出售推荐 | 同上 | 无俱乐部画像 |
| 租借建议 | 同上 | 无已完成租借样本 |
| 附加条款报价 | 结构可读，不能作为历史成交证据 | 30 条条款/6 条分期均来自 PENDING 行 |
| 直接调用 `learning_adjustment`（base=1,000,000） | `applied=false`，`basis="该俱乐部暂无学习画像"` | 临时 SQLite 实测 |
| UI 端到端推荐 | NOT_RUN | 未在真实界面触发，也未用 LLM 文本冒充样本 |

**不能用 LLM 解释文本当作“历史样本参与计算”的证据；本存档不具备合格成交样本。**

## 4. 埃弗顿对照：俱乐部绑定修复后的调整层

用新代码在埃弗顿副本上重新同步：

| 指标 | 值 |
| --- | ---: |
| PlayerInstance | 10,705 |
| `club_id` 已绑定 | **10,691** |
| `club_id` 仍为 NULL | 14（存档无当前俱乐部） |
| 跨存档错误绑定 | 0 |
| 学习事件 | 10,659 |
| 事件金额非空 | **0**（币种 UNKNOWN） |
| 俱乐部画像 | 2,729 |

逐球员调整探针：

```json
{"applied": false, "sample_size": 0, "club_id": 1, "club_priority": "global",
 "basis": "可用样本只有 0 个，低于最低样本 3，未调整报价"}
```

结论：俱乐部身份问题已修复（不再报“球员当前俱乐部未知”），当前唯一阻塞是**币种 UNKNOWN 导致金额样本为空**。

## 5. 状态汇总

| 项目 | 状态 |
| --- | --- |
| 历史样本进入估值/画像 | PASS（1,203 价格样本、2,729 画像） |
| 学习事件可回溯 | PASS |
| 请求级 request_id | PASS（新增，API 测试通过） |
| 逐球员金额调整 | PARTIAL（机制正确，币种阻塞） |
| 布莱顿真实成交推荐 | BLOCKED_BY_SOURCE（0 条已完成） |
| UI 真实推荐端到端 | NOT_RUN |
| LLM 文本冒充证据 | 未发生（0 次） |

## 6. 结论

AI 推荐链路的**计算与回退机制**是真实、可追溯的；布莱顿新存档没有合格历史样本，结果只能明确返回“样本不足”。发布说明必须声明：币种 UNKNOWN 与历史窗口缺失会限制金额类推荐，不能宣传为已具备完整学习推荐能力。
