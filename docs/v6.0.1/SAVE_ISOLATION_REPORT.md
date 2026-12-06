# V6.0.1 存档隔离报告

- 验收时间：2026-12-06
- 状态口径：PASS / PARTIAL / FAIL / BLOCKED / NOT_RUN

## 1. 隔离边界

| 对象 | 隔离键 | 说明 |
| --- | --- | --- |
| 窗口 `transfer_windows` | `fm_save_id` | 每个存档独立窗口、独立完成状态 |
| 交易 `transfers` | `fm_save_id` | 查询、统计、学习均按存档过滤 |
| 初始化状态 | 存档级 JSON 状态 | 同一存档重复启动直接返回既有结果 |
| 学习批次 | `batch_id = save_id:season:window_type` | 批次不可跨存档复用 |
| 学习事件/画像 | `fm_save_id` | 事件指纹含存档 ID |

## 2. 测试

`test_v601_dynamic_windows.py::test_save_isolation_and_repeat_initialization`：

- 两个存档各写 1 条窗口内交易；
- 分别初始化，批次 `discovered` 各为 1，批次前缀分别为两个 save_id；
- 两个初始化状态互不覆盖，均为 PARTIAL；
- 同一存档再次读取返回自己的状态。

`test_v601_market_closure.py::test_initialization_is_per_save_and_completed_is_not_rescanned`：

- 已完成存档再次 `initialize_market()` 返回 `skipped=true`；
- 另一个存档状态仍为 `NOT_STARTED`。

## 3. 真实环境

- 布莱顿与埃弗顿分别在独立临时 SQLite 中验收，未共享窗口或交易；
- 未读写用户正在使用的数据库；
- 未修改 FM27 存档。

## 4. 结论

存档隔离、重复初始化幂等、窗口/批次不混入其他存档：**PASS**。
