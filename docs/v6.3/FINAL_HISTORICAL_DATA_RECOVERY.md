# V6.3 FINAL 历史数据恢复

日期：2026-12-07

## 结论

| 窗口/数据 | 状态 | 说明 |
|---|---|---|
| 历史夏窗、冬窗的**球员流动** | VERIFIED_PARTIAL | `player_season_history` 可读取赛季级俱乐部归属 |
| 历史**逐笔成交金额** | BLOCKED_BY_SOURCE | FM27 存档在窗口结束后不持久化每笔费用 |
| 历史**完整条款** | BLOCKED_BY_SOURCE | 同上，无原始字段可解析 |
| 历史**俱乐部月度净转会额（聚合）** | VERIFIED_PARTIAL | `finances()` 提供月度聚合，非逐笔 |
| 历史注册变更 | VERIFIED | 与"已完成交易"严格分开保存 |

## 1. 已验证存在的原始结构

- `transfer_man`：当前/未来交易账本，窗口结束后旧行被清空。
- `person_record_history_dt` / `person_record_history_ls`：人物记录历史，可用于注册变更/履历。
- `person_db_changes`：对象变更日志。
- `trade_man`、`contract_man`、`news`、`tc_record_man`：合同、新闻、交易记录候选来源。

## 2. 历史金额为何无法逐笔恢复

1. 窗口关闭后，`transfer_man` 中该笔交易行被删除。
2. 存活的 section 中不存在"球员 UID + 买卖双方 + 金额 + 条款"的持久化记录。
3. 俱乐部财务仅保留**月度净额**，无法反推到单笔交易，也不能拆分固定费用与附加条款。

因此逐笔历史费用只能标记 `BLOCKED_BY_SOURCE`，禁止用现实转会数据或估算补全。

## 3. 已提供的真实历史事实

- `club_transfer_amount_months`：俱乐部月度净转会额（真实值，聚合口径）。
- `player_season_club_history`：球员每赛季所属俱乐部（真实值，赛季口径）。

两者均标注 `granularity=AGGREGATE/SEASON`，不作为逐笔成交金额使用。

## 4. 补救路径（不承诺已实现）

- 多份存档差异比对（交易发生前后）可识别球员归属变化，但仍不产生金额。
- 只有在旧存档中确实仍保留交易行时，才可能补齐；当前两份存档未发现。
