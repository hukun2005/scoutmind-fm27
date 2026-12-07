# V6.2 FM27 历史转会数据源突破报告（整合版）

> **V6.5 更正（2026-12-07）**：本文“历史逐笔费用 `HISTORY_NOT_PERSISTED`”的结论只适用于
> **已被 `transfer_man` 清理的旧窗口**。V6.5 实测证明：滚动窗口内的逐笔费用真实存在且可解析
> （布莱顿 351 笔 / 埃弗顿 1,203 笔，俱乐部→俱乐部覆盖率 91.88% / 58.28%），
> 并已用 `players.club_join_date` 与费用/身价比值交叉验证。详见
> `docs/ultimate_transfer_forensics/FINAL_RELEASE_REPORT.md` 与
> `docs/ultimate_transfer_forensics/FEE_AND_CLAUSE_RECOVERY.md`。

- 合并来源：PR #78（存档结构取证）+ PR #79（fmsave 高层 reader 突破）
- 真实存档：`hu kun-布莱顿.fm`（2026-08-17）、`hu kun-埃弗顿.fm`（2027-08-24），FM `27.1.1+2511875`
- fmsave：0.17.0（MIT）

## 总判定

| 结论项 | 状态 |
|---|---|
| 历史结构是否存在 | `SOURCE_DISCOVERED = YES` |
| 历史逐笔费用 | `HISTORY_NOT_PERSISTED`（BLOCKED_BY_SOURCE） |
| 历史完整条款 | `HISTORY_CLAUSES_NOT_PERSISTED`（BLOCKED_BY_SOURCE） |
| 历史球员流动（赛季级） | `SOURCE_VERIFIED（PARTIAL）` |
| 历史俱乐部月度净转会额（聚合） | `SOURCE_VERIFIED（PARTIAL）` |
| 历史注册变更 | `SOURCE_VERIFIED`（V6.1 已实现，本次复核） |

一句话：**有真实历史结构、有真实聚合金额与球员流动，但没有可验证的历史逐笔费用与条款。**

---

# A. 存档结构取证（原 PR #78）

## A.1 一句话结论

FM27 存档里确实存在**此前 Reader 完全未读取的历史结构**（共盘点出 Brighton 80 个 / Everton 247 个分区），
其中 `person_record_history_dt` + `person_record_history_ls` 是可按人精确还原的历史记录库；
但**没有任何已盘点结构提供可验证的历史转会费与条款**，`transfer_man` 仍然是当前/未来窗口的滚动账本，
`trade_man` 为 46 字节空占位。因此：

- 历史窗口的**注册变更**可以真实恢复（V6.1 已实现，V6.2 复核）；
- 历史窗口的**付费转会与条款**在当前可达数据源中**未发现可验证来源**（HISTORY_NOT_PERSISTED for fees）；
- 不把注册变更升级为完整转会，不编造费用/条款。

## A.2 新发现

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
5. **`trade_man` = 46 字节**，未保存任何交易；`contract_man` 仅为"合同号 + 日期"的 8 字节变更记录；
   `news` 为二进制新闻流，无可读费用文本；`tc_record_man`/`comp_history_dt`/`tc_league_history_dt`
   为俱乐部/赛事历史记录，非转会。

## A.3 各候选来源覆盖能力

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

## A.4 为什么不能宣布"历史费用突破"

- `person_record_history_dt` 的剩余字段与"当前俱乐部/球队 id"的校准一致率接近 0，
  说明字段编码（可能是 3 字节、索引或压缩引用）**尚未校准**，不能据此写入 `source_club_id`。
- 若强行把未校准字段当俱乐部/费用，会制造假交易，违反"未知费用不得写成 0、未知条款不得编造"。
- `news` 的前 20 万字节可读 ASCII 占比极低，且不含 `Brighton/transfer/million` 等文本，无法作为费用证据。

---

# B. fmsave 高层 reader 突破（原 PR #79）

## B.1 一句话结论

上述 A 部分的逐笔结论成立，但 A 部分**遗漏了 fmsave 0.17.0 已内置的两个高层 reader**，
它们提供项目此前未使用的真实历史事实：

1. `save.finances()` → 俱乐部**月度净转会额**（真实历史金额，聚合口径）；
2. `save.player_season_history()` → 球员**逐赛季所属俱乐部**（真实历史球员流动）。

因此「历史成交金额」并非完全 BLOCKED，而是 `READY_WITH_DECLARED_LIMITATIONS`：
**有真实金额（聚合）、有球员流动（赛季级），无逐笔费用与条款。**

## B.2 真实存档实测

| 指标 | 布莱顿（2026-08-17） | 埃弗顿（2027-08-24） |
| --- | ---: | ---: |
| 俱乐部月度财务行数 | 740 | 5,413 |
| 覆盖月数 | 2 | 14 |
| 非零净转会额行数 | 102 | 3,457 |
| Σ\|净转会额\|（GBP） | 1.33 亿 | 65.85 亿 |
| 球员赛季俱乐部行数 | 6,553 | 112,876 |
| 覆盖赛季 | 2025–2026 | 2025–2027 |
| 多俱乐部球员数 | 57 | 20,333 |

埃弗顿的月度净转会额分布与转会窗高度吻合：2027-01（7.84 亿）、2027-02（8.10 亿）、
2027-06（14.97 亿）、2027-07（18.28 亿）——对应冬窗与夏窗的真实资金流。

## B.3 边界与诚实口径

- `net_transfers` 是**俱乐部月度净额**（正数=净支出），不是逐笔成交价；入库时
  `granularity=AGGREGATE`，绝不冒充逐笔。
- `player_season_history` 只证明「球员某赛季在某俱乐部」，无逐笔日期、卖方、费用；
  不得升级为已完成的付费转会。
- 币种 = 存档基础货币（英格兰档 = GBP），由调用方显式传入，不凭符号猜测。
- 未知金额保留 `NULL`，不写 0。
- 两类数据不进入逐笔金额学习。

## B.4 与 A 部分的差异

| A 部分（PR #78） | B 部分（PR #79） |
| --- | --- |
| 只做底层 section 取证 | 补充 fmsave 高层 reader 实测 |
| 结论 `SOURCE_DISCOVERED / HISTORY_NOT_PERSISTED` | 新增 `finance_month`、`player_season_history` 两个 VERIFIED 源 |
| 未接入 pipeline | 接入 `transfer_ledger/sync.py`，幂等、失败不阻断 |

## B.5 最终判定

- 历史逐笔费用 + 完整条款：`BLOCKED_BY_SOURCE`（存档不持久化，已给出可复现证据）。
- 历史成交金额（聚合）+ 球员流动（赛季级）：`READY_WITH_DECLARED_LIMITATIONS`。
