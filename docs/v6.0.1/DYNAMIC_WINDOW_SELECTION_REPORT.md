# V6.0.1 动态历史转会窗口选择报告

- 验收时间：2026-12-06
- 代码：`feature/v6.0.1-dynamic-windows`
- 状态口径：PASS / PARTIAL / FAIL / BLOCKED / NOT_RUN

## 1. 服务

新增统一窗口选择服务 `transfer_windows.select_historical_windows()`：

输入：`save_id`、`verified_game_date`、`country_id` / `league_id`（或 country/league 名称）。

输出：

| 字段 | 说明 |
| --- | --- |
| `latest_completed_summer_window` / `latest_completed_winter_window` | 两个窗口独立计算；只含已结束窗口 |
| `season_id` / `window_type` / `start_date` / `end_date` / `completion_status` / `source` | 每个窗口的具体区间与来源 |
| `country_id` / `league_id` | 每个窗口独立携带所属国家/联赛 ID |
| `selection_timestamp` | 选择时刻 |
| `selection_rule_version` | `window-selection-1` |
| `evidence_source` | `reference_policy` / `unknown_no_trusted_date` / `default_reference` |
| `status` / `summer.status` / `winter.status` | `SELECTED` / `DATE_UNVERIFIED` / `WINDOW_RULE_UNKNOWN` |

规则：

- 不使用电脑系统日期；没有可信游戏日期时返回 `DATE_UNVERIFIED`，不生成任何日期。
- 国家/联赛没有规则时返回 `WINDOW_RULE_UNKNOWN`，不套用默认赛季。
- 夏窗只选夏窗、冬窗只选冬窗，两个窗口分别计算。
- 结束日严格早于游戏日期才算已结束；结束日当天仍视为开放窗口（沿用既有 `classify_window` 语义）。
- 未来窗口、当前开放窗口不进入初始学习。
- 规则版本化，日期政策变更时递增版本。

## 2. 日期矩阵（英格兰，参考政策）

| 游戏日期 | 最近已结束夏窗 | 最近已结束冬窗 |
| --- | --- | --- |
| 2026-07-01 | 2025/26（2025-06-14→09-01） | 2025/26（2026-01-01→02-02） |
| 2026-08-15 | 2025/26 | 2025/26 |
| 2026-10-01 | 2026/27（2026-06-14→09-01） | 2025/26 |
| 2027-01-15 | 2026/27 | 2025/26（当前冬窗不选） |
| 2027-03-01 | 2026/27 | 2026/27（2027-01-01→02-02） |
| 2027-07-01 | 2026/27 | 2026/27 |
| 2027-09-01 | 2026/27（结束日当天仍开放） | 2026/27 |
| 2027-09-02 | 2027/28（2027-06-14→09-01） | 2026/27 |
| 2027-11-01 | 2027/28 | 2026/27 |

以上全部由 `test_v601_dynamic_windows.py::test_selection_matrix_for_england` 断言。

## 3. 不同国家

| 国家 | 夏窗 | 冬窗 |
| --- | --- | --- |
| England | 06-14 → 09-01 | 01-01 → 02-02 |
| Spain | 07-01 → 09-01 | 01-02 → 02-02 |
| China | 06-20 → 07-31 | 01-01 → 02-28 |

测试：`test_window_rules_differ_by_country`。

## 4. 真实存档结果

| 存档 | 游戏日期 | 夏窗 | 冬窗 | 状态 |
| --- | --- | --- | --- | --- |
| 布莱顿（新档） | 2026-07-13 | 2025/26 | 2025/26 | SELECTED |
| 埃弗顿 | 2027-08-24 | 2026/27 | 2026/27 | SELECTED |

## 5. 结论

- 动态识别、独立计算、边界语义、国家差异、日期不可信与规则缺失：**PASS**。
- 未固定 2025/26 或 2026/27，未使用系统日期。
