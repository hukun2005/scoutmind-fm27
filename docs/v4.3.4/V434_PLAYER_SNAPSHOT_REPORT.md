# V4.3.4 Phase 3 — 球员快照与成长分析审计报告

## 1. 范围与结论

审计对象：`player_snapshots` 写入与读取、`latest_snapshot_id` 引用、canonical 选点、成长时间轴/速率/展望、青训新星识别、存档隔离、日期回退。

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| 快照 append-only | PASS | 唯一约束 `(player_instance_id, observed_at)`，重复观测跳过不覆盖 |
| `latest_snapshot_id` 维护 | PASS | 仅当新观测不早于当前最新时更新，历史回补不回退 |
| canonical 选点与冲突排除 | PASS | 只接受 `resolved/resolved_auto/resolved_manual`，冲突/待定不进成长分析 |
| 成长速率与展望 | PASS | 速率按观测区间计算；展望为带区间与不确定度的启发式，不伪装成精确 CA 预测 |
| 同一游戏日重复扫描去重 | PASS | 榜单按 `game_date` 去重；同日两扫不产生速率 |
| 日期回退 | PASS | `game_date` 缺失时回退 `observed_at.date()`，不伪造游戏日期 |
| 存档隔离 | PASS | 快照/实例/canonical 全部按 `fm_save_id` 隔离；跨存档快照被 canonical 拒绝 |
| 青训新星识别（U21 高潜自动关注） | PARTIAL | 规则正确且幂等，但刷新只评估 PA 排序前 200 名球员（见 §5） |
| 真实 FM27 存档端到端 | NOT_RUN | 本阶段无可用的真实存档与游戏进程，仅有合成数据验证 |

本阶段**未修改产品代码**：现有实现已覆盖任务要求，只补充了 4 个此前缺失的测试断言。

## 2. 数据模型与写入路径

数据模型（`backend/app/models.py`）：

- `PlayerSnapshot`（第 297–338 行）：`player_instance_id`、`observed_at`、`game_date`（可空）、`age/ca/pa/market_value/wage/minutes_played/...` 全部可空，缺失保持 NULL；唯一约束 `uq_snapshot_instance_time` 保证同一实例同一观测时刻只有一行。
- `PlayerInstance.latest_snapshot_id`（第 213 行）：物化最新快照引用，避免列表每次聚合全部历史。
- `PlayerAttributeValue`（第 341–353 行）：属性读数挂在快照上，唯一约束 `(player_snapshot_id, attribute_id)`。

写入路径（`backend/app/ingestion/importer.py`，`_snapshot` 第 931–1008 行）：

1. 先按 `(player_instance_id, observed_at)` 查重，已存在则 `snapshots_skipped += 1` 并返回；若旧行缺少最新引用则补上，但不覆盖已有引用。
2. 新快照带 `game_date=payload.scan.game_date`（可为 NULL）、`observed_at`、年龄/CA/PA/身价等。
3. 只有 `observed_at >= 当前最新观测时间` 才推进 `latest_snapshot_id`，并缓存本次导入的最新时间，避免历史回补把引用改回旧数据。
4. 年龄推导：`_age`（第 1523 行起）在 `record.age` 缺失时用 `game_date` 与出生日期推导；没有游戏日期时**不推导**，避免混入现实时间。

结论：写入侧满足 append-only 与“历史回补不覆盖新数据”，已有测试 `test_ingestion.py::test_snapshots_are_append_only`、`test_duplicate_observation_does_not_overwrite`、`test_v332_latest_snapshot.py::test_backdated_import_does_not_override_latest` 覆盖。

## 3. 读取与成长计算

`backend/app/analytics/canonical.py`：

- `select_canonical_snapshots`（第 15 行）先校验实例属于该存档；只取状态在允许集合内的 canonical，且要求 `canonical.game_date == snapshot.game_date or observed_at.date()`。
- 没有 canonical 行时按 `legacy_if_missing` 返回原始快照，并显式标记 `legacy_mode=True`、`canonicalization_pending=True`，调用方必须展示“未治理”状态。

`backend/app/analytics/development.py`：

- `growth_profile`（第 54 行）：输出时间轴点、区间速率、建议、展望、属性趋势与 canonical 元信息；无快照时给出 `canonicalization_pending` 或“无快照”的明确原因。
- `_rates`（第 461 行）：`GrowthRate = (CA_t − CA_t−1) / Δ月`；`months < 1` 的区间不给速率。
- `_outlook`（第 581 行）：只输出概率带与区间（`projected_low/high/center`），显式写明“这是等级与区间，不是精确 CA 预测”；缺 CA/PA/年龄/速率任一则不输出。
- `_dedupe_by_date`（第 427 行）：同一游戏日只保留最后一次观测。
- 日期读取统一为 `snapshot.game_date or snapshot.observed_at.date()`（第 431、442、797 行），即任务要求的日期回退。
- `development_board`（第 123 行）：先 SQL 选出≥2 个可用观测点的球员，再只读取 `(game_date, ca)` 排名，最后只为请求页物化完整 payload；结果按存档缓存并由 `query_cache.data_revision` 失效。

结论：计算语义与任务要求一致，已有 `test_v421_development_board.py`、`test_v42_p10_development_board.py`、`test_sm061c_canonical_timeline.py` 覆盖 canonical/legacy/分页/缓存失效/冲突排除。

## 4. 存档隔离

- 快照与实例均归属 `fm_save_id`；`select_canonical_snapshots` 对“实例不属于该存档”直接抛错。
- canonical 行若指向其他存档的快照，会被判定为日期/归属不符而排除（`test_sm061c_canonical_timeline.py::test_null_or_foreign_canonical_snapshot_is_rejected`）。
- 成长榜单查询全部带 `fm_save_id`（`_canonical_point_counts`、`_legacy_snapshot_counts`、`_latest_raw_ages`、`_board_overall_rates`）。
- 本阶段新增双存档测试：同名球员在两个存档各自计算 `ca_delta`（10 vs 3），实例数保持 2，不跨存档合并。

## 5. 青训新星识别

实现位置：`backend/app/services/watchlist.py`。

- 默认规则 `u21_high_pa`：`{"max_age": 21, "min_pa": 150}`，名称“青训潜力自动关注”（`_ensure_rules` 第 348 行）。
- `refresh`（第 276 行）：对 `list_players(sort="-pa", limit=200)` 的候选，年龄 ≤21 且 PA ≥150 的实例自动加入关注名单（`tag="自动关注"`, `source="rule"`），已存在则不重复；重复刷新只追加、不覆盖用户备注/状态。

已知限制（PARTIAL）：规则只评估“PA 排序前 200 名”候选。当存档中 PA≥150 的球员超过 200 人时，排在 200 名之后的合格球员不会被自动关注。该上限是为控制刷新成本而设的既有设计，本阶段按“无充分证据不改变行为”的原则未调整；如需全量覆盖，应改为按存档直查 `PlayerSnapshot`（年龄/PA 条件）并分批评估，而不是扩大 `list_players` 上限。

本阶段新增测试：`test_u21_high_pa_rule_autofollows_once` 验证“U21 且 PA≥150 自动关注、低 PA 与超龄不关注、重复刷新不重复添加”。

## 6. 新增测试（`backend/tests/test_v434_player_snapshot.py`）

| 测试 | 断言 |
| --- | --- |
| `test_development_board_is_isolated_between_saves` | 两个存档同名球员成长独立（ca_delta 10 / 3），实例数 2 |
| `test_timeline_falls_back_to_observed_at_when_game_date_missing` | 无 `game_date` 时时间轴日期取 `observed_at`，速率 5.0/月，标记 legacy |
| `test_same_day_rescans_are_one_observation` | 同日两扫：`months=0`、`per_month=None`、榜单 total=0 |
| `test_u21_high_pa_rule_autofollows_once` | U21 高潜自动关注 1 人，重复刷新 0 人，无提醒噪音 |

执行结果：新增 4 项全部通过；相关既有 34 项（导入、最新快照、成长榜单、canonical、关注名单）全部通过。

## 7. 遗留与后续

- 真实存档端到端验证：NOT_RUN（需真实 FM27 存档 + 游戏运行环境）。最小验证步骤：导入真实存档 → 触发两次不同 `game_date` 的扫描 → 调用 `/api/v1/development/board?min_age=23` 与 `/development/player/{instance_id}`，核对时间轴日期、速率与 `latest_snapshot_id` 指向。
- 青训新星识别的 200 人上限：记录为技术债候选，若后续确认大存档存在覆盖缺口，再按 §5 的方案改为直查快照并分批评估。
