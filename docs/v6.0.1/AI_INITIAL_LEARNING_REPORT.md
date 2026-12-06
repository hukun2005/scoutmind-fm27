# V6.0.1 AI 初始学习报告

- 验收时间：2026-12-06
- 状态口径：PASS / PARTIAL / FAIL / BLOCKED / NOT_RUN

## 1. 每窗口独立学习批次

`market_initialization.record_passive_window_state()` 现在输出 `initialization.batches`，每个窗口独立包含：

- `batch_id`（`save_id:season:window_type`）
- 窗口名称/赛季/起止日期/状态
- 发现、完成、验证、学习准入、排除
- 条款记录、完整/部分条款、分期
- 排除原因（未完成 / 未验证 / 类型不可学习）
- 数据来源、进度、最后更新时间
- `learning_version` 与 `selection_rule_version`

状态仅使用：`NOT_STARTED / SCANNING / COMPLETED / PARTIAL / BLOCKED_BY_SOURCE / WINDOW_RULE_UNKNOWN / DATE_UNVERIFIED / FAILED`。

## 2. 真实结果

| 存档/窗口 | 发现 | 验证 | 学习准入 | 条款 | 状态 |
| --- | ---: | ---: | ---: | ---: | --- |
| 布莱顿 2025/26 夏窗 | 0 | 0 | 0 | 0 | BLOCKED_BY_SOURCE |
| 布莱顿 2025/26 冬窗 | 0 | 0 | 0 | 0 | BLOCKED_BY_SOURCE |
| 埃弗顿 2026/27 夏窗 | 1 | 1 | 1 | 0 | PARTIAL |
| 埃弗顿 2026/27 冬窗 | 8 | 8 | 8 | 9 | PARTIAL |

- 两个窗口分别生成学习事件：夏窗 1 条、冬窗 8 条。
- 布莱顿没有合格真实样本，AI 不生成任何初始学习事件。

## 3. AI 是否真的使用样本

`learning_adjustment()` 新增 `sample_evidence`，返回实际学习事件与原始交易引用：

```json
{
  "event_id": 1,
  "event_key": "…",
  "game_date": "2026-01-01",
  "amount": 12000000,
  "currency": "EUR",
  "transfer_id": 1,
  "source_record_id": "t0"
}
```

回归：`test_learning_adjustment_applies_only_with_samples` 断言 3 条样本的 `source_record_id` 为 `t0/t1/t2` 且 `transfer_id` 非空，证明推荐可回溯到真实交易。

附加条款建议（`proposal_optimizer`）同时输出 `structure_evidence.sample_evidence`：

- `permanent` / `loans`：最多 5 条真实 `transfer_id`、`source_record_id`、日期、类型、费用；
- `clause_transfer_ids`：参与分期/强制买断比例计算的交易 ID；
- 回归：`test_proposals_use_historical_structure_ratios` 断言样本引用非空且条款样本 ID 为 5 条。

真实限制：

- 埃弗顿窗口事件金额非空 0 条（币种 UNKNOWN），逐球员调整返回 `sample_size=0` 并明确回退；
- 布莱顿无样本，返回“该俱乐部暂无学习画像”；
- 未用 LLM 文本冒充历史样本。

## 4. 结论

- 初始学习批次、准入、排除原因、版本与逐样本追踪：**PASS**。
- 真实金额学习：**PARTIAL / BLOCKED**（币种未知，不是伪造）。
- 买入/卖出/租借/条款建议在无样本时全部显式回退：**PASS**。
