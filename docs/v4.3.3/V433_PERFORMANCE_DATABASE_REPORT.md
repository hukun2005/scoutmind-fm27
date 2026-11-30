# V4.3.3 性能与数据库报告

日期：2026-11-30  
数据来源：真实验证库 `FM27-v432-verify.db`（save 2 埃弗顿 74,507 个 `player_instances`；save 3 北京国安 18,614）。  
压测脚本：[`tools/benchmark_v433_players.py`](file:///C:/Users/hukun/Desktop/FM27/tools/benchmark_v433_players.py)（只读 SELECT，无写入）。

## 1. 实测结果（每项 warmup 1 次 + 7 次采样）

### save 2 · 74,507 名球员

| 场景 | 命中总数 | P50 | P95 | max |
| --- | --- | --- | --- | --- |
| 全部球员 第 1 页 | 74,507 | 169.7 ms | 345.2 ms | 345.2 ms |
| CA ≥ 120，按 CA 倒序，第 1 页 | 5,554 | 319.3 ms | 351.5 ms | 351.5 ms |
| CA ≥ 120，按 CA 倒序，第 3 页（offset 100） | 5,554 | 327.2 ms | 328.2 ms | 328.2 ms |
| FW + 年龄 ≤ 30，按 CA 倒序 | 6,159 | 205.6 ms | 210.5 ms | 210.5 ms |
| 姓名搜索（单字符） | 46,956 | 362.7 ms | 370.7 ms | 370.7 ms |
| 筛选项 facets | — | 438.1 ms | — | — |

### save 3 · 18,614 名球员

| 场景 | 命中总数 | P50 | P95 |
| --- | --- | --- | --- |
| 全部球员 第 1 页 | 18,614 | 26.2 ms | 27.7 ms |
| CA ≥ 120 排序 -ca | 4,978 | 25.8 ms | 28.3 ms |
| CA ≥ 120 第 3 页 | 4,978 | 26.7 ms | 42.9 ms |
| FW + 年龄 ≤ 30 | 1,257 | 20.6 ms | 22.0 ms |
| 姓名搜索 | 11,490 | 29.8 ms | 31.7 ms |
| facets | — | 177.3 ms | — |

## 2. 结论

- 18k 规模：所有场景 < 45 ms，体验良好。
- 75k 规模：列表 170–370 ms，仍在 1 秒内，但**随规模近似线性增长**（18k→75k 约 6–12 倍），主要成本在：
  1. `latest_snapshot_subquery()` 的 `materialized UNION ALL legacy` 子查询，每页都做；
  2. `COUNT(*)` 对 union 子查询再算一次；
  3. 排序字段（ca）在子查询上无索引，需要临时 B-tree。
- facets 在 75k 规模 438 ms，属于可接受但可优化项。

## 3. 索引现状（`backend/app/models.py`）

| 表 | 当前索引 | 覆盖情况 |
| --- | --- | --- |
| `player_instances` | `fm_save_id`、`player_id`、`club_id`、`latest_snapshot_id`、`game_unique_id` | 列表分页主键路径 OK |
| `player_snapshots` | `fm_save_id`、`player_instance_id`、`(player_instance_id, observed_at)`、`import_job_id` | 缺少 `(fm_save_id, ca)` 等排序/筛选复合索引 |
| `players` | `full_name`、`normalized_name` | LIKE `%x%` 无法用索引，中文候选查询另走词典 |
| `clubs` | `fm_save_id`、`normalized_name` | OK |
| `transfer_history` | `(fm_save_id, transfer_date)`、`(fm_save_id, season, status)` | OK |

## 4. 建议（未在本轮实施，避免无测量回归）

1. **物化最新快照**：列表查询只走 `player_instances.latest_snapshot_id` 的 join，legacy union 仅在检测到 legacy 行时使用；预计可去掉一半以上成本。
2. **COUNT 缓存/近似**：筛选结果总数改用覆盖索引计数或短 TTL 缓存。
3. **排序索引**：为高频排序键建立 `(fm_save_id, ca)`、`(fm_save_id, market_value)` 等索引前，需先确认查询改为直连快照表（否则子查询用不上索引）。
4. 姓名搜索：短查询（1–2 字符）命中数万行，建议前端 ≥2 字符再触发，或使用 FTS5。

## 5. 未完成项

| 规模 | 状态 |
| --- | --- |
| 10k | **NOT_RUN**（无该规模的独立真实存档） |
| 30k | **NOT_RUN** |
| 60k | PARTIAL（save 2 为 74.5k，覆盖 60k 量级） |
| 100k | **NOT_RUN**（无该规模真实存档，未用合成数据冒充） |

任务书要求四档规模；本轮只用真实数据测了 18.6k 与 74.5k。合成 100k 需要造完整快照/俱乐部/身份数据，容易与真实分布偏离，故不纳入 PASS，明确标 NOT_RUN。
