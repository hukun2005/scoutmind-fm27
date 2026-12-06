# V6.2 FM27 全局历史转会数据源突破报告

- 分支：`feature/v62-global-historical-transfer-source`
- 基线：`a8cf6ab`（PR #76/#77 合并后，CI run 47648649213 全绿）
- 真实存档：`hu kun-布莱顿.fm`（2026-08-17）、`hu kun-埃弗顿.fm`（2027-08-24），FM `27.1.1+2511875`
- fmsave：0.17.0（MIT）
- 结论等级：`SOURCE_DISCOVERED = YES` / `SOURCE_VERIFIED = PARTIAL` /
  `HISTORY_COVERAGE_VERIFIED = NO`（费用/条款）/ `TRANSFER_CLAUSES_VERIFIED = NO`（历史）/
  `AI_LEARNING_VERIFIED = 仅当前窗口真实交易`

## 1. 一句话结论

FM27 存档里确实存在**此前 Reader 完全未读取的历史结构**（共盘点出 Brighton 80 个 / Everton 247 个分区），
其中 `person_record_history_dt` + `person_record_history_ls` 是可按人精确还原的历史记录库；
但**没有任何已盘点结构提供可验证的历史转会费与条款**，`transfer_man` 仍然是当前/未来窗口的滚动账本，
`trade_man` 为 46 字节空占位。因此：

- 历史窗口的**注册变更**可以真实恢复（V6.1 已实现，V6.2 复核）；
- 历史窗口的**付费转会与条款**在当前可达数据源中**未发现可验证来源**（HISTORY_NOT_PERSISTED for fees）；
- 不把注册变更升级为完整转会，不编造费用/条款。

## 2. 本次真正的新发现

1. **Reader 解析边界确实存在遗漏**：fmsave 0.17.0 + 现有项目 Reader 只覆盖当前账本与赛季统计，
   从未读取 `person_record_history_*`、`person_db_changes`、`trade_man`、`tc_record_man` 等历史结构。
2. **`person_record_history_ls` 索引已 100% 精确解码**：与 fmsave season-history 索引同格式
   （`03 01 tad. 04 00` 头，最终 `unit_bytes=42`，尾标记 `02 00`）。
   真实存档结果：Brighton 57,535 人分组 / 245,419 条记录；Everton 87,084 人分组 / 403,454 条记录，
   索引单元数与存档行数**完全相等**（`exact_coverage=true`）。
3. **`person_record_history_dt` 为 42 字节定长、按人分组的真实历史库**，年份字段（行内 +2）经真实档验证，
   范围 1900–2026（Brighton）/ 1900–2027（Everton）。其余字段语义未校准，按未解析处理。
4. **`transfer_man` 滚动性被双存档同时证伪/证实**：Brighton 已完成行只落在 2026-07..08；
   Everton 已完成行虽有 11,706 行，但 2025/26、2026/27 冬窗等已结束窗口仅剩个位数，属于被清理后的残留，
   不是完整历史。
5. **`trade_man` = 46 字节**，未保存任何交易；`contract_man` 仅为“合同号 + 日期”的 8 字节变更记录；
   `news` 为二进制新闻流，无可读费用文本；`tc_record_man`/`comp_history_dt`/`tc_league_history_dt`
   为俱乐部/赛事历史记录，非转会。

## 3. 各候选来源覆盖能力（详见 `V6_2_SOURCE_CAPABILITY_MATRIX.md`）

| 来源 | 历史窗口 | 球员 | 买卖双方 | 日期 | 费用 | 条款 | 状态 |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | --- |
| `transfer_man` | 否（仅当前） | 是 | 是 | 是 | 当前窗口是 | 当前窗口是 | SOURCE_PARTIALLY_AVAILABLE |
| `trade_man` | 否 | 否 | 否 | 否 | 否 | 否 | HISTORY_NOT_PERSISTED |
| `person_record_history_ls` | 索引 | 是（按人分组） | 否 | 年份 | 否 | 否 | SOURCE_VERIFIED（结构） |
| `person_record_history_dt` | 疑似 | 是 | 未校准 | 年份已验证 | 未校准 | 否 | SOURCE_EXISTS_BUT_NOT_PARSED |
| `person_db_changes` | 未知 | 含 uid | 未知 | 未知 | 否 | 否 | SOURCE_EXISTS_BUT_NOT_PARSED |
| `contract_man` | 否 | 否 | 否 | 是 | 否 | 否 | SOURCE_EXISTS_BUT_NOT_PARSED |
| `news` | 否（无可读文本） | 引号 | 未知 | 未知 | 未发现 | 否 | SOURCE_EXISTS_BUT_NOT_PARSED |
| `players.club_join_date`（V6.1） | 是 | 是 | 仅买方 | 是 | 否 | 否 | SOURCE_VERIFIED（注册） |

## 4. 为什么不能宣布“历史费用突破”

任务书要求：找到结构不等于成功，读取注册变更不等于完整转会。实测一致性检查显示：

- `person_record_history_dt` 的剩余字段与“当前俱乐部/球队 id”的校准一致率接近 0，
  说明字段编码（可能是 3 字节、索引或压缩引用）**尚未校准**，不能据此写入 `source_club_id`。
- 若强行把未校准字段当俱乐部/费用，会制造假交易，违反“未知费用不得写成 0、未知条款不得编造”。
- `news` 的前 20 万字节可读 ASCII 占比极低，且不含 `Brighton/transfer/million` 等文本，无法作为费用证据。

因此本报告明确给出**不可读边界**，而不是宣布突破完成。

## 5. 交付物

| # | 交付物 | 文件 |
| --- | --- | --- |
| 1 | 历史交易数据源突破报告 | 本文件 |
| 2 | 原生存档结构研究 | `V6_2_NATIVE_SAVE_STRUCTURE.md`、`SECTION_INVENTORY.md` |
| 3 | 运行时数据结构研究 | `V6_2_RUNTIME_STRUCTURE.md` |
| 4 | 候选来源覆盖矩阵 | `V6_2_SOURCE_CAPABILITY_MATRIX.md` |
| 5 | 新历史读取实现 | `backend/app/services/fm27_transfer_forensics/history_sources.py` |
| 6 | 多源重建/去重 | 沿用 V6.1 `transfer_ledger/sync.py` + `registration_history.py`（未改语义） |
| 7 | 完整条款读取报告 | `V6_2_SOURCE_CAPABILITY_MATRIX.md` §条款、`V6_2_AI_LEARNING_VERACITY.md` |
| 8 | 埃弗顿验收 | `V6_2_EVERTON_ACCEPTANCE.md` |
| 9 | 布莱顿验收 | `V6_2_BRIGHTON_ACCEPTANCE.md` |
| 10 | 双窗口覆盖 | `V6_2_DUAL_WINDOW_COVERAGE.md` |
| 11 | AI 学习真实性 | `V6_2_AI_LEARNING_VERACITY.md` |
| 12 | CI/性能回归 | `V6_2_CI_PERFORMANCE.md` |
| 13 | 独立 PR | 见 PR 链接 |
