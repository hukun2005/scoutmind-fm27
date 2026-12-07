# DATA SOURCE CAPABILITY MATRIX — 数据来源能力矩阵

图例：`VERIFIED` 真实样本可验证；`PARTIAL` 部分可验证；`NOT_PERSISTED` 存档不保存；`NOT_PARSED` 结构存在但语义未校准；`BLOCKED` 无安全读取路径。

| 数据源 | 分区/Reader | 球员 | 买卖双方 | 日期 | 逐笔费用 | 分期 | 附加条款 | 二转分成 | 租借月费 | 历史旧窗口 | 状态 |
|---|---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|---|
| `transfer_man`（当前赛季滚动账本） | 本项目行遍历 + fmsave | 是 | 是 | 是 | **是** | 是 | 是 | 是 | 是 | 否 | `VERIFIED`（当前窗口） |
| `transfer_man`（旧窗口） | 同上 | — | — | — | 否 | 否 | 否 | 否 | 否 | — | `NOT_PERSISTED` |
| `players.club_join_date` | fmsave `players()` | 是 | 仅买方 | 是 | 否 | 否 | 否 | 否 | 否 | 是 | `VERIFIED`（注册事实） |
| `contracts().chain` | fmsave `contracts()` | 是 | 相邻俱乐部 | 是 | 否 | 否 | 合同条款 | — | — | 部分 | `PARTIAL` |
| `contracts().clauses` | fmsave `contracts()` | 是 | 当前俱乐部 | 合同期 | 否（解约金/出场费等合同条款） | 否 | 是 | 是（分成%） | — | 当前合同 | `PARTIAL` |
| `finances()` | fmsave | 俱乐部 | — | 月 | 聚合净额 | 否 | 否 | 否 | 否 | 是（月度） | `PARTIAL`（AGGREGATE） |
| `player_season_history()` | fmsave | 是 | 赛季俱乐部 | 赛季 | 否 | 否 | 否 | 否 | 否 | 是 | `PARTIAL` |
| `transfer_offers()` / `loan_offers()` | fmsave（`transfer_man`，执教俱乐部过滤） | 是 | 是 | 是 | 活跃报价金额 | 是 | 是 | 是 | 是 | 否 | `VERIFIED`（本档返回 0 条活跃报价） |
| `trade_man` | 原始分区 | 否 | 否 | 否 | 否 | 否 | 否 | 否 | 否 | 未知 | `NOT_PARSED` |
| `contract_man` | 原始分区 | 否 | 否 | 是 | 否 | 否 | 否 | 否 | 否 | 变更日志 | `NOT_PARSED` |
| `person_record_history_dt` | 原始分区 | 是（分组） | 否 | 年份 | 未校准 | 否 | 否 | 否 | 否 | 疑似 | `NOT_PARSED` |
| `person_db_changes` | 原始分区 | 含 UID | 否 | 未校准 | 否 | 否 | 否 | 否 | 否 | 变更日志 | `NOT_PARSED` |
| `news` | 原始分区 | 文本不足 | 否 | 否 | 否 | 否 | 否 | 否 | 否 | 否 | `NOT_PARSED` |
| 运行时内存 | 游戏进程 | — | — | — | — | — | — | — | — | — | `BLOCKED` |
| 注册变更（V6.1） | `club_join_date` 窗口聚合 | 是 | 买方 | 是 | 否 | 否 | 否 | 否 | 否 | 是 | `VERIFIED`（无费用） |

## 关键结论

1. **唯一被证实可提供逐笔费用的来源是 `transfer_man` 的当前滚动窗口**。
2. 旧窗口费用：`NOT_PERSISTED`（存档会清理），无法从静态存档恢复。
3. `contracts()` 提供真实**合同条款**（解约金、出场费、进球奖、二转分成百分比），
   但这些是“球员与当前俱乐部的合同条款”，不是“某笔历史转会的附加条款”；两者不可混为一谈。
4. 运行时读取 `BLOCKED`，有充分证据，不是未尝试。
