# V6.2 原生存档结构研究报告

本文所有数据来自真实存档只读解压，未修改存档、未写数据库。

## 1. 分区规模

| 存档 | 分区数 | 说明 |
| --- | ---: | --- |
| `hu kun-布莱顿.fm` | 80 | 新开档不久，历史分区较小 |
| `hu kun-埃弗顿.fm` | 247 | 已运行多个赛季，历史分区显著增多 |

全量分区清单见 `SECTION_INVENTORY.md`（由真实存档索引生成）。

## 2. 候选历史分区实测

| 分区 | Brighton 字节 | Schema | 容器标记 | 结论 |
| --- | ---: | ---: | --- | --- |
| `transfer_man` | 3,753,526 | 36 | `tad.` | 当前/未来滚动账本 |
| `trade_man` | 46 | 11 | `tad.` | 空占位 |
| `person_record_history_dt` | 10,307,606 | — | `tmc.` | 42 字节定长历史库（结构已解） |
| `person_record_history_ls` | 1,211,842 | 4 | `tad.` | 上述历史库索引（100% 解出） |
| `person_db_changes` | 597,820 | — | `tmc.` | 人员变更日志（语义未校准） |
| `contract_man` | 4,916 | 14 | `tad.` | 合同变更（合同号+日期） |
| `news` | 21,387,763 | 2964 | `tad.` | 二进制新闻流 |
| `tc_record_man` | 23,592,859 | 24 | `tad.` | 俱乐部记录库 |
| `comp_history_dt` | 3,918,373 | — | `tmc.` | 赛事历史 |
| `tc_league_history_dt` | 4,540,112 | — | `tmc.` | 联赛历史 |
| `tc_history_dt` | 23,801 | — | `tmc.` | 俱乐部按日期历史 |
| `used_player_data` | 3,103,842 | 36 | `tad.` | 球员使用数据 |

## 3. `person_record_history_ls` 索引结构（已验证）

与 fmsave season-history 索引同格式：

```
header   = 03 01 'tad.' 04 00
singles  = u32 count + values
lists    = u32 list_count + list_count × (u32 n + n × adjacent-delta u32)
free     = u32 count + values
unit     = u32 unit_bytes      # 实测 42
footer   = 02 00               # 实测；不是 fmsave 已知的 06 00
```

验证结果：

| 存档 | 分组数 | 单元数 | unit_bytes | footer | 存档行数 | exact_coverage |
| --- | ---: | ---: | ---: | --- | ---: | :---: |
| Brighton | 57,535 | 245,419 | 42 | `0200` | 245,419 | ✅ |
| Everton | 87,084 | 403,454 | 42 | `0200` | 403,454 | ✅ |

任何 unit/footer/覆盖不一致都会抛 `HistoryStructureError`，不返回部分结果。

## 4. `person_record_history_dt` 行结构（部分验证）

- 头部：`03 01 'tmc.' 02 00`，正文 = 42 字节 × N，实测无余数。
- 行内偏移 +2 的 u16 = 年份，真实档验证范围 1900–2026 / 1900–2027。
- 其它字段：**未校准**。我们用“当前俱乐部一致率”做字段校准，最高一致率仍接近 0，
  说明俱乐部引用不是简单的 u16/u32 直连，可能是索引或压缩引用。
- 因此本模块只暴露可验证的**年份分布与结构完整性**，不输出买方/卖方/费用。

## 5. 与 fmsave 0.17.0 的关系

fmsave 公开 Reader 覆盖：players / staff / clubs / contracts / fixtures / tables /
player_season_history / player_season_stats / transfer_offers / loan_offers / transfer_windows 等。
**不包含** `person_record_history_*`、`person_db_changes`、`trade_man` 的历史转会读取。
本次发现正是其解析边界之外的区域。
