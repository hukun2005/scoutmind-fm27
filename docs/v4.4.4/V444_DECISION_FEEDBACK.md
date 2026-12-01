# V4.4.4 决策反馈与策略改进

## 记录链路

AI 推荐 → 用户是否采纳 → 用户在游戏内实际报价 → 对方是否接受 → 是否完成 → 实际金额/条款。

实现：`proposal_optimizer.record_decision_feedback` 写入既有 `decision_records`（不新建重复表）。

| 字段 | 说明 |
|---|---|
| `kind` | `transfer_proposal` |
| `subject_type/subject_id` | 球员实例 |
| `action` | 方案结构 |
| `status` | `adopted` / `rejected` |
| `outcome` | 真实结果；未确认保持 NULL |
| `outcome_amount` | 实际成交金额；未知保持 NULL |
| `recommendation_json` | 方案与真实条款 |
| `dedupe_key` | 存档 + 球员 + 结构，幂等 |

## 硬规则

1. AI 预测**不**自动回流为真实交易样本；
2. 未确认的结果保持 NULL，不补 0；
3. 只有用户确认的真实结果进入评估与画像；
4. 实际报价与交易操作仍由用户在 FM27 内决定，Reader 只读。

## 策略改进（离线）

- 用 `learning_evaluation.evaluate_price_model` 做回测；
- 新旧策略比较写入 `learning_evaluations`（含算法版本）；
- 参数版本化，可回滚；
- 禁止无验证地在线修改核心决策规则。

## API

- `POST /api/v1/transfers/{instance_id}/proposals/feedback`
- `POST /api/v1/market/learning/evaluate`
- Agent 工具：`get_learning_quality`

## 验证

`test_proposals_need_price_evidence_and_feedback_is_recorded`：采纳后 `status=adopted`，`outcome/outcome_amount` 保持 NULL。
