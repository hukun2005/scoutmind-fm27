# 比赛统计数据源审计（V6.5）

- 审计日期：2026-12-07
- 活动存档：`fm_saves.id=3`
- 当前来源：`fmsuperscout`（FMSuperScout 导出）
- 运行时读取器：build 26797085 → `Unsupported`，内存读取保持关闭
- 结论：**BLOCKED** —— 当前可访问的数据源没有提供比赛统计，禁止用 0 或示例数据代替

## 1. 需求字段与真实能力

| 需求字段 | 协议模型 | 数据库 | 当前真实值 | 状态 |
| --- | --- | --- | --- | --- |
| 出场 | `SeasonStatisticsRecord.appearances` | `player_statistics.appearances` | 0 行；快照 `appearances` 全 NULL | `NOT_READ` |
| 首发 | `starts` | 有 | 0 行 | `NOT_READ` |
| 替补 | 无独立字段（可由出场−首发送出，但不得推断） | 无 | — | `NOT_READ` |
| 上场时间 | `minutes_played` | 有 | 0 行；快照 `minutes_played` 全 NULL | `NOT_READ` |
| 进球 | `goals` | 有 | 0 行 | `NOT_READ` |
| 助攻 | `assists` | 有 | 0 行 | `NOT_READ` |
| 黄牌 | **协议无字段** | **无列** | — | `NOT_READ` |
| 红牌 | **协议无字段** | **无列** | — | `NOT_READ` |
| 平均评分 | **协议无字段** | **无列** | — | `NOT_READ` |
| 赛事 | `competition` | 有 | 0 行 | `NOT_READ` |
| 赛季 | `period` | `season` | 0 行 | `NOT_READ` |
| 比赛日期 | 协议为赛季聚合，无逐场日期 | 无逐场表 | — | `NOT_READ` |

## 2. 代码链路证据

| 环节 | 位置 | 行为 |
| --- | --- | --- |
| 协议 | `backend/app/ingestion/protocol.py` `SeasonStatisticsRecord` | 可选块；读取器不能读时省略 |
| FMSuperScout 适配器 | `backend/app/ingestion/adapters/fmscout.py` | 硬编码 `statistics: False` 和 `statistics: []` |
| 导入器 | `backend/app/ingestion/importer.py` `_upsert_statistics` | 只有 payload 带统计块才写入 |
| 覆盖率 | `backend/app/ingestion/importer.py` `_coverage` | 原实现只识别 `dict`，协议是 `list` → 统计覆盖率永远 0.0（已修复为识别非空 list/dict） |
| 可信度 | `backend/app/analytics/trust.py` | 统计指标按 `PlayerStatistic` 行数判断 |
| 面板 | `backend/app/services/data_quality.py` | 比赛层四个字段统一返回 `NOT_READ` + 阻塞原因 |
| 运行时读取器 | `desktop-shell` / Reader | build 26797085 返回 Unsupported，未回退旧偏移量 |

## 3. 真实库证据

| 查询 | 结果 |
| --- | --- |
| `SELECT count(*) FROM player_statistics` | 0 |
| 最新快照 `appearances IS NOT NULL` | 0 / 48,350 |
| 最新快照 `minutes_played IS NOT NULL` | 0 / 48,350 |
| `player_snapshots.goals/assists` 非空 | 0 / 48,350 |
| 导入批次 `coverage_json.statistics` | 0.0 |

## 4. 已修复的确定性 bug

原 `_coverage` 使用：

```python
sum(1 for row in players if isinstance(row.get("statistics"), dict))
```

协议中 `statistics` 是 `list[SeasonStatisticsRecord]`，因此即使未来读取器上报非空列表，覆盖率仍会是 0.0。已改为识别非空 `list`/`dict`，并新增测试 `test_nonempty_statistics_block_is_counted_in_import_coverage`：

- 构造带一条赛季统计的导入；
- 断言 `coverage.statistics == 1.0`；
- 断言 `statistics_created == 1`。

该修复只修正“是否检查到统计数据”的判断，不会凭空产生真实统计。

## 5. 为什么不能显示 0

- 0 出场与“没有读取到出场”是两种完全不同的语义。
- 当前来源明确返回空统计块，因此正确状态是 `NOT_READ`，不是 `MISSING`，更不是 0。
- 表现分析、平均评分、牌数、逐场日期在数据源可用前保持不可用。

## 6. 解除阻塞所需条件

1. FMSuperScout 导出增加赛季统计块；或
2. 运行时读取器支持 build 26797085 并读取球员赛季统计；或
3. 提供包含统计的静态存档解析路径。

在此之前：

- `player_statistics` 保持空表；
- 比赛表现页面显示“尚未读取/数据源不支持”；
- AI 不得使用比赛统计生成结论；
- 不得用示例数据、虚拟数据或推测数据填充。

## 7. 结论

| 项目 | 状态 |
| --- | --- |
| 统计协议 | 存在（缺少牌与评分字段） |
| 统计读取 | 不可用 |
| 数据库写入 | 0 行 |
| 覆盖率 bug | 已修复 |
| 真实比赛统计验收 | `BLOCKED` |
| 是否允许 AI 使用 | 否 |
