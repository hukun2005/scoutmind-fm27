# V4.4.2 学习效果评估

## 目标

用可复核指标替代“学习完成百分比”。

## 指标

`app/services/learning_evaluation.py`

| 指标 | 方法 |
|---|---|
| 价格模型误差 | 对每笔已完成且已披露金额的交易，用同位置、同赛季其它交易中位价作为预测值，计算 MAE / MAPE |
| 条款偏好分布 | `transfer_clauses` 按类型计数与占比 |
| 样本数量 | 完成交易数、有价交易数、条款数、画像俱乐部数 |
| 覆盖情况 | 窗口扫描状态与全球覆盖状态 |

## 样本门槛

- `MIN_EVAL_SAMPLE = 8`；
- 不足 8 条：`status = INSUFFICIENT_SAMPLE`，不输出误导性百分比；
- ≥8：`low`；≥30：`medium`。

## 评估只使用真实数据

- 未验证交易、AI 预测、`synthetic` 数据不进入；
- 评估结果写入 `learning_evaluations`，保留样本量、时间窗口与算法版本；
- 不把评估值反向写回真实交易事实。

## API 与工具

- `POST /api/v1/market/learning/evaluate`
- `GET /api/v1/market/learning/quality`
- Agent 工具：`get_learning_quality`

## 测试

- `test_market_initialization_reports_blocked_sources`：无样本时状态为 BLOCKED/PARTIAL；
- `test_save_isolation`：不同存档样本完全隔离。
