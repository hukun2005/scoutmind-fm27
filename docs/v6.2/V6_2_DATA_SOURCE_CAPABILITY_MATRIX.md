# V6.2 历史转会数据源能力矩阵（修正版）

> 基线：`main` @ `a8cf6ab`（V6.1）。真实存档：`hu kun-布莱顿.fm`（2026-08-17）、
> `hu kun-埃弗顿.fm`（2027-08-24），FM `27.1.1+2511875`，fmsave `0.17.0`。
>
> 本版修正了前一版 `feature/v62-global-historical-transfer-source` 的结论：
> 前一版只做了底层 section 取证，遗漏了 fmsave 0.17.0 已内置的两个高层 reader。
> 逐笔历史费用/条款仍是 BLOCKED，但「历史成交金额（聚合）」与「历史球员流动」已可真实读取。

## 1. 结论等级

| 项 | 状态 |
| --- | --- |
| 历史逐笔成交金额 + 完整条款 | `BLOCKED_BY_SOURCE`（存档不持久化） |
| 历史俱乐部月度净转会额（聚合） | `VERIFIED`（fmsave `finances()`） |
| 历史球员逐赛季所属俱乐部 | `VERIFIED`（fmsave `player_season_history()`） |
| 币种（基础货币） | `PARTIALLY_VERIFIED`（英格兰档 = GBP） |

## 2. 数据源能力矩阵

| 字段 | `transfer_man` | `fmsave_finance_month` | `fmsave_player_season_history` | `club_join_date`（V6.1） |
| --- | --- | --- | --- | --- |
| 数据源名称 | 现行转会账本 | 俱乐部月度财务 | 球员赛季历史 | 球员加盟日期 |
| 数据位置 | `transfer_man` section | `game_db`（fmsave `finances()`） | `person_record_history_*`（fmsave `player_season_history()`） | `game_db`（fmsave `players()`） |
| 读取方式 | 自有 forensics（schema 35/36） | fmsave 高层 reader | fmsave 高层 reader | fmsave 高层 reader |
| 数据范围 | 全俱乐部（当前/未来窗） | 全俱乐部（月度） | 全球员 | 全球员 |
| 历史覆盖 | 否（滚动，旧窗清空） | 是（埃弗顿 14 个月） | 是（3 赛季） | 是 |
| 买方 | 是 | 否（仅俱乐部自身） | 是（该赛季俱乐部） | 是（当前俱乐部） |
| 卖方 | 是 | 否 | 否 | 否 |
| 成交日期 | 是 | 否（月度） | 否（赛季粒度） | 是（加盟日） |
| 交易类型 | 是 | 否 | 否 | 部分（租借） |
| 固定费用 | 是（当前窗） | 否（仅净额） | 否 | 否 |
| 分期/附加/条款 | 是（当前窗） | 否 | 否 | 否 |
| 币种 | 基础货币 | 基础货币（GBP） | 无金额 | UNKNOWN |
| 数据可信级别 | `SOURCE_PARTIALLY_AVAILABLE` | `VERIFIED`（聚合） | `VERIFIED`（俱乐部） | `SOURCE_VERIFIED` |
| 真实存档证据 | 3,171 / 11,706 当前窗成交 | 740 / 5,413 行 | 6,553 / 112,876 行 | 10,543 / 15,272 注册变更 |

## 3. 关键边界（必须保留）

1. `net_transfers` 是**俱乐部月度净额**（正数=净支出），不是逐笔成交价，`granularity=AGGREGATE`。
2. `player_season_history` 只证明「球员某赛季在某俱乐部」，**无逐笔日期、卖方、费用**。
3. 币种是存档基础货币；英格兰档 = GBP，不凭 `£/€/$` 符号猜测。
4. 未知金额保留 `NULL`，绝不写 0 冒充已知。
5. 以上两类数据**不进入逐笔金额学习**；可作为俱乐部财务与球员流动的历史参考。

## 4. 交付实现

- 适配层：`backend/app/services/historical_transfer_sources.py`
- 模型：`ClubTransferAmountMonth`（`club_transfer_amount_months`）、
  `PlayerSeasonClub`（`player_season_club_history`）
- 迁移：`e1f2a3b4c5d6`（chained to `a7c9e1f3b5d7`）
- 测试：`tests/test_v62_historical_transfer_sources.py`（6 项）
- 验收：`scripts/v62_historical_transfer_sources_acceptance.py`
- 接线：`transfer_ledger/sync.py`（`_import_historical_transfer_sources`，幂等、失败不阻断账本）
