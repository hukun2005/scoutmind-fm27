# V4.2.1 P0 — 工程基线与现状审计

> 原则：先核对真实状态，再决定改什么。本文件记录本次工作的起点，不包含任何未经测量的「已优化」结论。

## 1. 仓库与分支

| 项 | 值 |
| --- | --- |
| 主仓库 main | `8e78b1d`（Merge PR #40 `feature/v4.0-05-premium-light`） |
| origin/main | `8e78b1d`（与本地一致，无落后提交） |
| V4.2 工作分支 | `feature/v4.2-intelligent-workspace` @ `67e458a`（比 main 多 14 个提交） |
| V4.2 PR | #41，仍为 OPEN，**未合并** |
| V4.2.1 分支 | `feature/v4.2.1-real-data-performance`，从 `67e458a` 切出 |
| 起始工作区 | 干净，无未提交改动 |

### 为什么从 V4.2 分支切出而不是从 main

V4.2 的 P10 已经重写了发展榜单的批量加载、P11 已经修正合同文案与真实数据验收口径。这些改动仍在 PR #41 中未合并。若从 main 切出，会重复实现同一批优化并产生冲突；若直接合并 #41，又违反「不自动合并 PR」的约束。因此本次在 V4.2 分支之上叠加，最终以独立分支 + 独立 PR 交付，由用户决定合并顺序。

## 2. 现有实现盘点

### 2.1 后端接口

| 领域 | 路由 | 关键实现 |
| --- | --- | --- |
| 球员发展榜单 | `GET /api/v1/development/board` | `backend/app/analytics/development.py::development_board` |
| 球员发展详情 | `GET /api/v1/development/player/{id}` | `growth_profile` |
| 数据治理概览/队列/详情/审核 | `backend/app/api/…` → `app/quality/review.py` | canonical 审核，只追加审计 |
| 球员列表 | `GET /api/v1/players` | `app/analytics/players.py` |
| 引援隐性价值 | `GET /api/v1/recruitment/…` | `app/analytics/recruitment.py`，属性按需加载 |

### 2.2 发展榜单的当前实现（P10 之后）

1. 一次性读取整份存档所有快照的 `(player_instance_id, age)`，在 Python 里统计每个球员的快照数与最新年龄。
2. 预筛「快照 ≥ 2 且最新年龄 ≤ `min_age`」。
3. `select_canonical_snapshots_bulk` 按 `IN` 批量加载候选球员的全部快照与 canonical 行。
4. 纯函数计算时间轴、月均成长、分类、展望、建议，排序后 `rows[:limit]`。

已消除 N+1，但在 54,570 球员 / 148,070 快照规模下仍需把**全部**快照与 canonical 行水合为 ORM 对象，并对**全部**候选球员算完整成长/展望/建议，最后才截取前 `limit` 条。

### 2.3 数据治理前端

`frontend/src/views/GovernanceView.vue`：

- `loadOverview / reloadQueue / selectRow` 各自独立 `try/catch`，失败通过 `ElMessage` 提示，队列失败用 `DataTable :error` 局部展示。
- **没有** `AbortController`，**没有**请求序号或「存档/筛选版本」守卫；快速切换筛选或存档时，旧响应可能覆盖新结果。
- 没有把「请求取消」与「后端离线」区分开。

### 2.4 全局错误与离线判定

`frontend/src/api/client.ts`：

- axios 超时 20s；超时（`ECONNABORTED`）与取消（`ERR_CANCELED`）都会走 `status === null` 分支，被统一归一化为 `network_error`。
- `ApiError.isNetworkError` 只判断 `code === 'network_error'`。
- `ErrorState.vue` 对 `isNetworkError` 追加「请先启动后端：uvicorn …」提示；`App.vue` 在 bootstrap 失败时把标题改成「无法连接后端」。

结论：**任一慢请求超时或被取消，都会被展示成「后端离线」**，这正是任务书 P2 要修的问题。

### 2.5 现有测试覆盖

| 层 | 覆盖 |
| --- | --- |
| 后端 pytest | 100+ 文件，含 `test_v42_p10_development_board.py`（批量=单人语义）、`test_sm061b/c/e`（canonical 治理）、`test_save_isolation` 等 |
| 前端 Playwright | `frontend/tests/e2e/v4.2-*.spec.ts` 共 9 个文件；全量 **138/138 PASS**（单 worker，2.4m，本次审计开始时后台复跑确认） |
| 构建 | `npm run build`（vue-tsc + vite） |
| C# | `dotnet build ScoutMind.sln -c Release`（仅在涉及 readers 时执行） |

## 3. 真实只读库

| 项 | 值 |
| --- | --- |
| 路径 | `%TEMP%\sm-v4-05\real.db`（只读副本） |
| 存档 | save 1「演示存档」、save 2「真实数据样本 FMSuperScout 2026-07-14」 |
| save 2 规模 | 54,570 球员 / 148,070 快照 / 48,089 名球员 ≥ 2 快照 |
| canonical 覆盖 | 54,570 行，恰好每人 1 行：`resolved` 10,669 / `needs_review` 43,901 |
| 结果 | 每人最多 1 个 canonical 点 → 发展榜单 `total = 0`（真实结果，不是性能失败） |
| 索引 | `ix_snapshot_instance_observed(player_instance_id, observed_at)`、`ix_player_observation_canonicals_player_instance_id`、`ix_canonical_save_status(fm_save_id, status)` |

## 4. 已解决问题（V4.2 已交付）

- 发展榜单 N+1：改为批量加载 + 纯函数计算，真实库从 > 60s 降到热调用 ~1.9s。
- 引援隐性价值全量属性加载：改为按需加载，真实库 HTTP 6.26s → 1.30s。
- 阵容/发展/表现/首页首屏串行：改为并行请求。
- 阵容/发展/表现的旧响应覆盖新页面：递增序号守卫（治理页尚未覆盖）。
- 空态/数据不足/筛选无结果/错误四态组件：`EmptyState.vue` + `LoadingBlock.vue` + `ErrorState.vue`。
- 合同负数文案与「12 个月内到期」口径修正。

## 5. 仍然存在的问题（本次目标）

| 编号 | 问题 | 现状 |
| --- | --- | --- |
| R-1 | 发展榜单仍需水合全量快照与 canonical 行，并为所有候选算完整成长/建议 | 真实库 2.02s，虽已达标但缺少 SQL 预筛与按需物化证据 |
| R-2 | 发展榜单无按存档隔离缓存 | 每次进入都重算 |
| R-3 | 超时 / 请求取消被归一化为 `network_error`，界面显示「无法连接后端」 | `client.ts` 未区分 |
| R-4 | 治理页无请求取消、无过期响应隔离、无筛选版本守卫 | 仅 `ElMessage` 提示 |
| R-5 | 数据可信度标签分散、口径不统一 | 只在部分页面出现 |
| R-6 | AI 报告未严格区分事实/计算/推断/未知，推荐球员跳转不完整 | 待核 |
| R-7 | 缺少可重复运行的真实数据验收脚本 | 只有手工计时报告 |
| R-8 | canonical 未规范化导致发展榜单 total=0 | 需真实治理决策，无法自动伪造 |

## 6. 本次计划修改的文件（预计，实际以提交为准）

- `backend/app/analytics/development.py`：SQL 预筛候选 + 轻量速率预排序 + 仅物化前 N 名；接入 `query_cache`。
- `backend/app/services/query_cache.py`：`data_revision` 纳入 canonical 版本，审核决策后缓存失效。
- `backend/app/analytics/canonical.py`：批量 canonical 读取显式按 `id` 排序，锁定既有顺序语义。
- `backend/app/api/routes_development.py`：保持契约不变（仅内部实现变化）。
- `frontend/src/api/client.ts`：区分 `canceled` / `timeout` / `network_error`，增加 `isCanceled` / `isTimeout`。
- `frontend/src/components/ErrorState.vue`：只有真正的 `network_error` 才提示启动后端。
- `frontend/src/views/GovernanceView.vue`：`AbortController` + 请求版本守卫 + 局部失败隔离。
- `frontend/src/views/DevelopmentView.vue`、`PerformanceView.vue`、`SquadView.vue`：同类守卫补齐（如缺）。
- 新增 `frontend/src/components/TrustBadge.vue` 等可信度组件与类型。
- 新增 `scripts/verify_v421_real_data.py`（验收脚本）与 `docs/v4.2.1/acceptance/` 产物。
- 新增测试：发展榜单大数据分页 / 缓存失效 / 请求取消 / 存档切换隔离 / 数据缺失展示。

## 7. 需明早真实数据才能确认的项目

1. 多 `game_date` 的真实存档下，发展榜单在有 ≥ 2 个 canonical 点时是否返回非空且排序正确。
2. canonical 审核通过后，榜单缓存是否立即失效并出现新数据。
3. 50,000 人规模下 P95 是否满足 < 3s（当前只读副本只有单一 game_date，无法构造真实成长序列）。
4. 合同/年龄基于存档 `game_date` 而非现实系统时间的口径（跨模块历史遗留）。
5. 真实 AI 总监任务的端到端耗时与工具调用记录。
6. 存档切换隔离在真实多存档下的表现。

以上项目在本次自动化中会标记为 `BLOCKED_BY_REAL_DATA` 或 `NOT_RUN`，不得写 PASS。
