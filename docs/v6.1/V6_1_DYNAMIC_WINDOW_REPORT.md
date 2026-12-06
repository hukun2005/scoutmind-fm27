# V6.1 动态窗口报告

## 1. 规则

- 输入：可信游戏日期 + 执教俱乐部国家/联赛。
- 夏窗、冬窗分别取最近一个 `end_date < game_date` 的窗口。
- 结束日当天仍算开放；不使用系统日期；无规则返回 `WINDOW_RULE_UNKNOWN`。
- 版本：`window-selection-1`。

## 2. 三窗口模型

修复前当游戏日期处于夏窗时，`ensure_windows(include_open=True)` 用当前夏窗替换历史夏窗。V6.1 新增 `ensure_learning_windows()`：

| 窗口 | 角色 |
| --- | --- |
| 最近已结束夏窗 | 历史初始批次 |
| 最近已结束冬窗 | 历史初始批次 |
| 当前开放夏窗 | CURRENT 增量批次（不进入历史初始总数） |

## 3. 真机窗口

布莱顿（2026-08-17，England）：

| 赛季 | 类型 | 起止 | 状态 |
| --- | --- | --- | --- |
| 2025/26 | SUMMER | 2025-06-14 → 2025-09-01 | PARTIAL |
| 2025/26 | WINTER | 2026-01-01 → 2026-02-02 | PARTIAL |
| 2026/27 | SUMMER | 2026-06-14 → 2026-09-01 | PARTIAL（CURRENT） |

艾弗顿（2027-08-24）：2026/27 夏、2026/27 冬、2027/28 当前夏。

## 4. 测试

- 8 个游戏日期矩阵。
- 夏窗结束日 2027-09-01 / 09-02 边界。
- England / Spain / China 规则差异。
- `DATE_UNVERIFIED` 与 `WINDOW_RULE_UNKNOWN` 区分。
- 三窗口同时存在（`test_learning_windows_keep_historical_summer_and_current_summer`）。
