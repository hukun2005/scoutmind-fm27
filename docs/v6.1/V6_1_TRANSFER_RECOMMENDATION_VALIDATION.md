# V6.1 转会建议验证

## 1. 买入建议

真实卖方俱乐部 5339，4 条永久转出事件，调用 `learning_adjustment(direction="buy")`：

- `sample_size=0`（金额/币种不可用，比值样本不足）
- `sample_evidence` 返回 4 条真实事件
- 示例：event 1812 → transfer 2768 → `tm-622416305b9dda260bb40c98`，window 3
- 报价倍数 1.0，原因明确为币种未标注

## 2. 卖出建议

同一俱乐部 `direction="sale"` 使用相同的卖方事件口径；没有可用金额时返回可追溯样本与 `multiplier=1.0`，不伪造调整。

## 3. 租借建议

俱乐部 5260，`direction="loan"`：

- 返回 2 条 `LOAN_COMPLETED` 样本
- event 1329 → transfer 2107 → `tm-e2adf0441304da527771aa17`
- event 1260 → transfer 1944 → `tm-81ac862...`
- 每条含 window_id=3、season 2026/27、learning_version=v6.1

## 4. 条款建议

`proposal_optimizer.structure_evidence.sample_evidence`：

- `permanent` / `loans` 最多 5 条真实交易
- `clause_transfer_ids` 最多 5 个条款交易 ID
- 回归测试断言引用非空

## 5. 结论

- 建议→样本→原始记录链路：**PASS**。
- 金额倍数：**PARTIAL**（币种未知显式回退）。
- 未使用 LLM 文本作为历史样本。
