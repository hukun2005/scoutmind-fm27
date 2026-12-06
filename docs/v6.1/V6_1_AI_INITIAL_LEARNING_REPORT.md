# V6.1 AI 初始学习报告

## 1. 批次

布莱顿活跃存档：

| 批次 | 赛季 | 阶段 | 发现 | 验证 | 部分验证 | 准入 | 条款 | 状态 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 夏窗 | 2025/26 | HISTORICAL | 9,767 | 0 | 9,767 | 0 | 0 | PARTIAL |
| 冬窗 | 2025/26 | HISTORICAL | 3,531 | 0 | 3,531 | 0 | 0 | PARTIAL |
| 夏窗 | 2026/27 | CURRENT | 3,173 | 2,057 | 1,114 | 2,057 | 3,103 | PARTIAL |

历史初始批次不把当前开放窗口计入；当前窗口作为独立增量批次，避免违反“开放窗口不进入初始学习”。

## 2. 实际学习

- 学习事件：2,057 条，全部来自真实 `transfer_man` 完成交易。
- 事件覆盖 955 个买方/卖方俱乐部。
- 每条事件含：
  - `save_id`（事件表 `fm_save_id`）
  - `window_id / season_id / window_type`
  - `transfer_id / source_record_id`
  - `learning_version = v6.1`
  - `evidence_level`

示例：

```
event_id=2008, transfer_id=3189, source_record_id=tm-f359bae94ce2342af7cfd98f
window_id=3, season_id=2026/27, window_type=SUMMER, learning_version=v6.1
```

## 3. 不合格样本

- 历史注册变更 13,298 条：`PARTIALLY_VERIFIED`，`learning_eligible=False`。
- 金额币种未知：事件 `amount=None`，不做金额倍数调整。
- 未解析身份的 1,114 条：不进入事件学习。

## 4. 状态

- 事件产生、窗口追溯、批次隔离：**PASS**。
- 历史窗口金额/条款学习：**BLOCKED_BY_SOURCE**。
- 当前窗口 AI 学习：**PASS（2,057）**。
