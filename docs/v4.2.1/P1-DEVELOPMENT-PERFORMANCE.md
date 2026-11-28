# V4.2.1 P1 — 球员发展页面性能

> 结论先行：真实只读副本上 `/api/v1/development/board` 冷调用 **2.04s → 0.136s（函数级）/ 0.094s（HTTP）**，缓存命中 0.005s。成长率、潜力区间、评分与建议公式**未改动**；本次榜单仍为 `total=0`，原因是 canonical 尚未规范化（真实结果，不是性能失败）。

## 1. 起点与测量方法

| 项 | 值 |
| --- | --- |
| 数据 | `%TEMP%\sm-v4-05\real.db`（只读副本），save 2：54,570 球员 / 148,070 快照 |
| 方法 | 直接调用 `development_board(session, 2, limit=30, min_age=23)` 三次取最小值；再用 uvicorn HTTP 复测 |
| 优化前 | 函数级 2.037 / 1.743 / 1.799s（min 1.74s）；V4.2 P10 记录的 HTTP 值为 2.02s |

## 2. 根因（P10 之后仍存在的浪费）

P10 已消除 N+1，但每次请求仍然：

1. 读取整份存档 148,070 条快照的 `(instance_id, age)` 并在 Python 里逐行计数；
2. 对**全部**候选球员（48,089 名有 ≥2 快照）批量水合 `PlayerSnapshot` ORM 对象与 canonical 行；
3. 为**全部**候选球员计算时间轴、月均成长、展望、建议；
4. 最后才 `rows[:limit]` 截取 30 条。

即：为了返回 30 条，做了 48,089 人的完整计算。

## 3. 修改

`backend/app/analytics/development.py`：

1. **SQL 预筛候选**（`_canonical_point_counts` / `_legacy_snapshot_counts`）：
   - 有 canonical 的球员，只统计「状态可用且能链接到同日快照」的 canonical 点数，`HAVING COUNT >= 2`；
   - 完全没有 canonical 行的球员，退化为原始快照计数（与既有 legacy 语义一致）；
   - 两种路径互斥，不会重复计数。
2. **SQL 取最新原始年龄**（`_latest_raw_ages`）：与旧实现一致，年龄过滤仍基于最新**原始**快照，而不是 canonical 点。
3. **轻量速率预排序**（`_board_overall_rates`）：只读取 `(日期, CA)` 两列，用与 `_rates` 完全相同的公式（`ΔCA / Δ月`，`Δ月 >= 1` 才计入，四舍五入 4 位）复算整体月均成长，排序得到本页球员。
4. **只物化当页**（`_development_board_uncached`）：仅对前 `limit` 名调用 `select_canonical_snapshots_bulk`，再计算时间轴、展望与建议，输出结构与字段完全不变。
5. **按存档缓存**：`query_cache.cached(..., name="development_board", params={limit, min_age})`，60 秒 TTL，键含 `save_id` 与 `data_revision`。

`backend/app/analytics/canonical.py`：canonical 读取显式 `ORDER BY id`，锁定 `_assemble` 的既有顺序语义，使预排序与详情计算一致。

`backend/app/services/query_cache.py`：`data_revision` 增加 `max(canonical.id)` 与 `max(canonical_action.id)`。原因：人工审核只更新 canonical 状态、不新增主键，若版本号只看快照/实例/转会，审核后榜单缓存会保持旧结果。审核动作是只追加表，新动作一定会改变版本号。

`backend/app/api/routes_development.py`：**未改动**，HTTP 契约不变。

## 4. 语义保持证据

新增 `backend/tests/test_v421_development_board.py`（6 个用例，全部 PASS）：

| 用例 | 覆盖 |
| --- | --- |
| `test_canonical_path_matches_single_profile_and_pages` | 有 canonical 时，榜单的 `overall_per_month / recent_per_month / classification / outlook / advice_top` 与单人 `growth_profile` 完全一致；`limit=2` 只返回 2 条但 `total=3` |
| `test_legacy_players_without_canonical_rows_still_appear` | 无 canonical 行时回退原始快照，结果与单人一致 |
| `test_age_filter_uses_latest_raw_snapshot` | `min_age` 语义不变（19 排除 / 23 保留 / None 不限） |
| `test_cache_is_invalidated_by_new_snapshot` | 新增快照后月均成长 4.0 → 6.0，缓存未复用旧值 |
| `test_canonical_review_action_changes_data_revision` | 审核动作使 `data_revision` 变化，缓存失效 |
| `test_large_page_is_bounded_but_total_is_complete` | 600 名球员下 `limit=25` 只物化 25 条，`total=600`，分页稳定 |

既有用例 `test_v42_p10_development_board.py`（2/2）、`test_intelligence / sm061b / sm061c / sm061e / v332_cache / sm058`（53/53）全部通过。

## 5. 测量结果

### 5.1 真实只读副本（save 2，54,570 球员）

| 场景 | 优化前 | 优化后 |
| --- | --- | --- |
| 函数级冷调用 | 1.74–2.04s | **0.136s** |
| 函数级重复调用（缓存命中） | 1.74–2.04s | **0.000–0.001s** |
| HTTP 冷调用（uvicorn 8011） | 2.02s（P10 记录） | **0.094s** |
| HTTP 重复调用 | 2.02s | **0.005s** |

阶段耗时（冷）：

| 阶段 | 时间 |
| --- | --- |
| `_has_canonical_rows` | 0.042s |
| `_canonical_point_counts` | 0.029s |
| `_legacy_snapshot_counts` | 0.049s |
| `_latest_raw_ages` | 0s（无候选） |
| 合计 | ~0.12s |

### 5.2 目标对照

| 规模 | 目标 P95 | 本次可验证结论 |
| --- | --- | --- |
| 1,000 人 | < 500ms | 自动测试 600 人；真实库 54,570 人 0.136s，满足 |
| 10,000 人 | < 1.5s | 真实库规模更大且满足 |
| 50,000 人 | < 3s | 真实库 54,570 人 0.136s（冷）/ 0.094s（HTTP） |

**重要限定**：该真实库只有单一 `game_date`，canonical 每人仅 1 行，因此榜单为空、候选数为 0。它证明了「空结果不再做全量水合」，但**没有**验证「有 48,000 名真实成长球员时的完整计算耗时」。后者需要明早的多日期真实存档，验收脚本会标记为 `BLOCKED_BY_REAL_DATA`，不得据此写 PASS。

## 6. 未做与遗留

- 未新增数据库索引：当前查询计划在 54,570 人规模下各阶段均 < 50ms；若明早多日期存档显示 canonical 扫描成为瓶颈，再评估 `(fm_save_id, status, player_instance_id)` 复合索引，避免无依据的迁移。
- canonical 未规范化导致榜单为空，需要真实治理决策，不自动伪造。
- 成长公式、潜力区间、建议规则均未修改。
