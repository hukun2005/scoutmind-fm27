# V4.3.2 性能与数据库报告

## 1. 现状审计（先查再改）

| 表 | 现有索引 | 用途 |
| --- | --- | --- |
| player_instances | `(fm_save_id, save_local_uid, uid_occurrence)` 唯一、`game_unique_id`、`fm_save_id`、`club_id`、`(fm_save_id, club_id)`（b8f3） | 存档球员、俱乐部名单 |
| player_snapshots | `(player_instance_id, observed_at)`、`player_instance_id` | 最新快照子查询 |
| player_availability | `(player_instance_id, observed_at)` | 可用性最新记录 |
| transfer_history | `(fm_save_id, transfer_date)`、唯一 `(fm_save_id, source_record_id)` | 转会列表 |
| opportunity | `(fm_save_id, opportunity_type, active)`、`(fm_save_id, is_primary, active)`、评分/球员/scan | 雷达 |
| squad_diagnostics | `(fm_save_id, created_at)` | 最近一次诊断 |
| manager_career_spells | `(fm_save_id, start_observed_at)`、`(fm_save_id, is_current)` | 当前任期 |
| decision_records | `(fm_save_id, created_at)`、`(fm_save_id, status)`、`dedupe_key` 唯一 | 决策闭环 |
| agent_tasks | `(fm_save_id, created_at)`、`status`、`(fm_save_id, context_version)` | 任务列表/隔离 |

审计结论：核心查询已有索引，**不存在必须重建表的问题**；本轮只补两个高频复合索引。

## 2. 本轮新增索引

迁移 `c0d1e2f3a4b5_v432_indexes.py`：

| 索引 | 表 | 列 | 对应查询 |
| --- | --- | --- | --- |
| `ix_transfer_save_season_status` | transfer_history | `(fm_save_id, season, status)` | `collect_market` / `market_baseline` 的赛季+完成状态过滤 |
| `ix_agent_tasks_save_status` | agent_tasks | `(fm_save_id, status)` | 任务列表与活动任务查询 |

说明：`ix_instance_save_club` 已由 `b8f3d2a6c1e9` 创建，本轮不重复创建（首次尝试因重复创建失败，已修正）。

## 3. 迁移验证（本地 SQLite）

```
alembic upgrade head            # f7a8b9c0d1e2 → a8b9c0d1e2f3 → b9c0d1e2f3a4 → c0d1e2f3a4b5
alembic downgrade f7a8b9c0d1e2  # 三级全部回滚成功
alembic upgrade head            # 再次升级成功
alembic current                 # c0d1e2f3a4b5 (head)
```

结果：PASS。测试使用独立临时 SQLite 文件，未触碰真实存档。

## 4. 查询与接口层

| 项 | 本轮处理 | 说明 |
| --- | --- | --- |
| `GET /context/current` | 新增 `include_versions` 参数 | 前端首屏可先取轻量上下文，需要数据版本时再取 |
| `recruitment_needs` | 复用 `squad_overview` + `roster` | 不重复查询；预算未知不触发额外表 |
| `director_brief` | 只读聚合 7 个既有服务 | 无写操作；无数据时短路 |
| 诊断输入 | `collect_context_inputs` 单一入口 | 避免多处重复摘要计算 |

## 5. 未完成 / 未验证

- PostgreSQL 16 本地未安装：迁移与索引在 PG 上的验证依赖 CI `postgres-migrations` job，本地标记 `NOT_RUN`。
- 大数据量（10 万球员）压力测试未执行：无真实大数据样本，标记 `NOT_RUN`；不伪造耗时数字。
- Reader 性能：C# 只读读取本轮未修改；断线恢复已有机制，未做真实 FM27 验证（BLOCKED）。
- 前端 ECharts 重绘与请求去重：Phase 5 统一处理，未做量化对比。
