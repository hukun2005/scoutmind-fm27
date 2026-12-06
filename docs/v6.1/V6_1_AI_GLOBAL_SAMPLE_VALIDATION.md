# V6.1 AI 全局样本验证

## 1. 样本规模

| 指标 | 布莱顿 | 艾弗顿 |
| --- | ---: | ---: |
| 学习事件 | 2,057 | 9,880 |
| 涉及俱乐部 | 955 | — |
| 用户俱乐部相关事件 | 1 | — |

- 样本不按“用户执教俱乐部”过滤，来自全存档真实交易。
- 用户俱乐部相关事件仅 1 条，原因是部分转会球员未绑定 `PlayerInstance`；属于身份链接缺口。

## 2. 样本追溯

事件 `evidence_json` 包含：

- `transfer_id`
- `source_record_id`
- `window_id`
- `season_id`
- `window_type`
- `evidence_level`
- `learning_version`

例：

```
event 1812 → transfer 2768 → tm-622416305b9dda260bb40c98
window_id=3, season_id=2026/27
```

## 3. 推荐实际调用

使用真实卖方俱乐部 5339（4 条永久转出事件）调用
`learning_adjustment(direction="buy")`：

- 返回 4 条 `sample_evidence`；
- 每条含事件 ID、交易 ID、原始 record ID、window_id；
- 金额倍数为 1.0，原因是币种未标注；
- 返回 `amount_known=False`，明确不是用 LLM 文本冒充样本。

租借方向（俱乐部 5260）返回 2 条 `LOAN_COMPLETED` 样本，同样可追溯。

## 4. 结论

- “AI 实际使用样本而非只看事件数量”：**PASS（结构/数量/租借方向）**。
- 金额倍数学习：**PARTIAL**，币种未知时显式回退。
- 历史注册变更没有绑定学习事件：**按设计排除**，不伪造。
