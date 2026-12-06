# V6.2 各候选数据源覆盖能力矩阵

状态口径来自任务书 §7/§14：
`SOURCE_NOT_FOUND` / `SOURCE_EXISTS_BUT_NOT_PARSED` / `SOURCE_PARTIALLY_AVAILABLE` /
`SOURCE_VERIFIED` / `HISTORY_NOT_PERSISTED`。

## 1. 结构级矩阵（Brighton 实测）

| 来源 | 存在 | 历史窗口 | 球员身份 | 卖方 | 买方 | 交易日期 | 转会性质 | 固定费用 | 浮动条款 | 分期 | 买断 | 状态 |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | --- |
| `transfer_man` | ✅ | ❌ 仅当前 | ✅ | ✅ | ✅ | ✅ | ✅ | 当前✅ | 当前✅ | 当前✅ | 当前✅ | SOURCE_PARTIALLY_AVAILABLE |
| `trade_man` | ✅(46B) | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | HISTORY_NOT_PERSISTED |
| `person_record_history_ls` | ✅ | 索引 | ✅ 分组 | ❌ | ❌ | 年份 | ❌ | ❌ | ❌ | ❌ | ❌ | SOURCE_VERIFIED |
| `person_record_history_dt` | ✅ | 疑似 | ✅ | 未校准 | 未校准 | 年份✅ | ❌ | 未校准 | ❌ | ❌ | ❌ | SOURCE_EXISTS_BUT_NOT_PARSED |
| `person_db_changes` | ✅ | 未知 | 含 uid | 未知 | 未知 | 未知 | ❌ | ❌ | ❌ | ❌ | ❌ | SOURCE_EXISTS_BUT_NOT_PARSED |
| `contract_man` | ✅ | ❌ | ❌ | ❌ | ❌ | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ | SOURCE_EXISTS_BUT_NOT_PARSED |
| `news` | ✅ | ❌ | 引用 | 未知 | 未知 | 未知 | ❌ | 未发现 | ❌ | ❌ | ❌ | SOURCE_EXISTS_BUT_NOT_PARSED |
| `tc_record_man` | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | SOURCE_EXISTS_BUT_NOT_PARSED |
| `comp_history_dt` | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | SOURCE_EXISTS_BUT_NOT_PARSED |
| `tc_league_history_dt` | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | SOURCE_EXISTS_BUT_NOT_PARSED |
| `tc_history_dt` | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | SOURCE_EXISTS_BUT_NOT_PARSED |
| `used_player_data` | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | SOURCE_EXISTS_BUT_NOT_PARSED |
| `players.club_join_date`（V6.1） | ✅ | ✅ | ✅ | ❌ | ✅ | ✅ | 部分 | ❌ | ❌ | ❌ | ❌ | SOURCE_VERIFIED（注册） |

## 2. 条款能力结论

- **当前窗口**：`transfer_man` 的条款/分期在 V6.1 已实现并通过真实档验收。
- **已结束历史窗口**：没有发现任何可验证的固定费用、浮动条款、分期、买断字段。
  `person_record_history_dt` 的候选大额字节窗口无法稳定校准为费用，禁止据此写入。
- 因此 `TRANSFER_CLAUSES_VERIFIED`（历史）= **NO**，不是 PARTIAL。

## 3. 为什么 `person_record_history_dt` 只能算“未解析”

我们做了字段校准实验：把每条历史记录的候选字段解释为俱乐部引用，与球员当前俱乐部比对。
在抽样 6,000 名球员上，最高一致率仍接近 0。说明：

- 要么该结构不是“俱乐部履历”（可能是纪录/荣誉历史）；
- 要么俱乐部引用使用未识别的索引/压缩编码。

在语义校准前，任何“卖方/费用”输出都属于猜测，按任务书必须拒绝。
