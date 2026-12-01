# V4.4.0 市场初始化

## 用户体验

用户点击「开始市场学习」，系统自动：

1. 读取当前存档身份（`FmSave`）与可信游戏日期（`game_clock.resolve`）；
2. 推导最近夏窗/冬窗（`transfer_windows.ensure_windows`）；
3. 通过可用来源采集历史交易（当前真实可用：CSV/JSON 导入）；
4. 写入全球覆盖（`global_market_coverage`）；
5. 同步结构化条款（`transfer_clauses`）；
6. 生成初始市场知识（复用 `market_knowledge.market_baseline`）；
7. 更新 `TransferLearningSession.last_learning_at`。

## 游戏日期规则

- 只有 `GameClock.is_verified` 为真时才推导窗口起止；
- 不可信时窗口 `start_date/end_date = NULL`，`coverage_status='UNKNOWN'`；
- 绝不使用电脑系统日期推断游戏内赛季。

## 窗口推导

- 赛季标签：7 月起算，例如 2026-08-01 → `2026/27`；
- 夏窗参考区间：6/1 – 9/1；冬窗：1/1 – 2/1；
- 不同国家窗口不一致时保留原始交易日期，窗口归属标注不确定。

## 可恢复与幂等

- `initialize_market(..., resume=True)` 不删除既有窗口/覆盖，只增量重算；
- 重复调用不会重复写条款（dedupe_key 兜底）；
- 后台任务类型 `MARKET_INIT` 已接入 `background_scan`：支持进度、检查点、取消与重启恢复；
- 单存档同锁键（`market`）只允许一个活跃初始化任务。

## API

- `GET /api/v1/market/learning/status`
- `POST /api/v1/market/learning/initialize`
- `GET /api/v1/market/windows`
- `GET /api/v1/market/coverage`

## 完成判定

- 有真实交易样本 → `PARTIAL`；
- 无任何真实交易 → `BLOCKED`；
- `global_complete` 恒为 `false`，直到出现可验证的全球来源。

## 验证

`tests/test_v440_market_learning.py::test_market_initialization_reports_blocked_sources`
