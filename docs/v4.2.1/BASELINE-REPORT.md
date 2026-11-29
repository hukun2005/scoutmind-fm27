# V4.2.1 工程基线报告（BASELINE-REPORT）

> 执行日期：2026-11-29
> 仓库：`C:\Users\hukun\Desktop\FM27-v4-2`
> 本报告是 V4.2.1 → V4.2.4 全量任务的第一阶段产物，所有后续结论以本基线为准。

## 1. 仓库与分支状态

| 项目 | 值 |
|---|---|
| 当前分支 | `feature/v4.2.1-real-data-performance` |
| 分支 HEAD | `f77448f`（V4.2.1 P6/P7 收尾提交，已推送 origin） |
| 分支基点 | `67e458a`（`feature/v4.2-intelligent-workspace`，即 PR #41 头） |
| `main` | `8e78b1d` |
| `origin/main` | `8e78b1d`（与本地 main 一致） |
| 工作区 | 开始盘点时干净，无其他 Agent 的未提交修改 |

### PR 状态（`gh pr list`）

- **PR #41** `V4.2 智能工作台…` 分支 `feature/v4.2-intelligent-workspace`：**OPEN，未合并**。
- PR #37 / #36 / #34 / #33 仍为 OPEN；#35 / #38 / #39 / #40 已合并。
- 结论：本任务基于 PR #41 分支之上继续，**不合并、不覆盖** PR #41；新增提交全部落在
  `feature/v4.2.1-real-data-performance`，由其承载 V4.2.1–V4.2.4。

## 2. CI 现状（`.github/workflows/ci.yml`）

已有 job（无重复工作流）：

| Job | 覆盖内容 | 结论 |
|---|---|---|
| `backend` | 全新 SQLite `upgrade head → downgrade -1 → upgrade head` + 全量 `pytest -q` | 存在，保留 |
| `security` | 上传/身份/Agent 隔离回归（`test_p1_security`、`test_sm050` 等） | 存在 |
| `dotnet` | `dotnet build ScoutMind.sln -c Release` + Desktop Agent 测试 + Reader 单元/集成 + 兼容清单 selfcheck | 存在 |
| `frontend` | `npm ci` + `npm run build`（含 `vue-tsc` 类型检查） | 存在 |
| `postgres-migrations` | PostgreSQL 16 服务 + `scripts/pg_migration_validation.py` + `tests/test_pg_migrations.py` | 存在 |
| `playwright` | `npm run test:e2e` 全量 | 存在 |

缺口：缺少“迁移 head 常量与实际 head 一致”的显式守卫（本轮补齐）。

## 3. 数据库迁移链

迁移目录：`backend/alembic/versions`，单一线性链，无分叉。

链尾（从 V3.3.2 起）：

```
a9f2c6d31b84  V3.3.2-05.2 俱乐部关联后台
 → b1f4d7e82c90  V3.3.2-07 transfer_feedback
 → c7d2f8a41b60  V3.3.2-08 在线学习四表
 → b8e4d1c7f2a9  V3.3.3-01 Agent Runtime（agent_tasks / agent_task_events / agent_approvals）
 → c4d5e6f7a8b9  V3.3.3-02 性能索引（head）
```

### 已定位的 CI 失败根因

`tests/test_v332_07_migration_roundtrip.py` 与 `test_v332_08_migration_roundtrip.py`
把 `upgrade head` 的落点硬编码为 `c7d2f8a41b60`（V3.3.2-08 时代）。之后新增了
`b8e4d1c7f2a9`、`c4d5e6f7a8b9` 两个迁移，实际 head 已前移，断言变成
`assert 'c4d5e6f7a8b9' == 'c7d2f8a41b60'`。

- 不是迁移逻辑错误：两个新迁移的 `upgrade` / `downgrade` 均成对（建表/建索引 ↔ 删索引/删表）。
- 不是数据丢失：往返测试的 seed 数据在 upgrade/downgrade 后仍存在。
- 纯粹是测试常量过期。修复方式见 `V4.2.1-CI-REPORT.md`。

### 链级审计结果（本地 SQLite）

在临时库上执行 `upgrade head → downgrade base → upgrade head` 全链路通过，
最终 `alembic current` = `c4d5e6f7a8b9 (head)`；`scripts/check_migration_safety.py` 预检通过。
PostgreSQL 侧依赖 CI 的 `postgres-migrations` job（本地无 PG 实例，标 `NOT_RUN`）。

## 4. SaveGameClock 现状（V4.2.2 的基线）

**仓库中不存在统一的游戏时间服务**：没有 `SaveGameClock`、`game_clock` 或等价抽象。

当前“参考日期”实现分散，且存在 **静默回退到电脑系统日期** 的路径：

| 文件 | 行为 |
|---|---|
| `backend/app/analytics/squad.py:943` | `_reference_date`：取存档最新 `game_date`，否则 `date.today()` |
| `backend/app/services/transfer_radar.py:92` | 同上，独立一份实现 |
| `backend/app/analytics/deals.py:792` | `today()` 直接返回 `date.today()` |
| `backend/app/analytics/recruitment.py:1232` | `_months_until` 用 `date.today()` |
| `backend/app/analytics/transfers.py:626` | 无快照时用 `date.today()` 算年龄 |
| `backend/app/services/transfer_strategy.py:375` | `snapshot.game_date or date.today()` |
| `backend/app/services/transfer_director.py:228` | `… or date.today()` 算合同剩余 |
| `backend/app/services/transfer_director.py:1390` | `date.today() - 30d` 统计近期转会 |
| `backend/app/ingestion/importer.py:1455` | 报文无 `game_date` 时用 `utcnow().date()` 推导年龄 |
| `backend/app/analytics/simulator.py:244` | `generated_at` 用 `date.today()`（模拟运行时间戳，非业务日期） |

风险：A/B 存档切换、游戏日期早于/晚于系统日期时，合同剩余月数、年龄、近期转会统计会
随电脑时间漂移，且无法从响应中识别是否 fallback。

另：`GET /system/data-health` 里 `game_date` 当前硬编码为 `null`，前端拿不到可信游戏日期。

## 5. 历史快照 → 成长分析链路（V4.2.2 的基线）

真实只读副本：`%TEMP%\sm-v4-05\real.db`（1.07 GB），存档 2「真实数据样本 FMSuperScout 2026-07-14」。

| 指标 | 数值 |
|---|---:|
| 球员实例 | 54,570 |
| 原始快照 | 148,070 |
| 有 ≥2 条原始快照的球员 | 48,181（另有 44,012 人有 ≥2 个不同 `observed_at` 日期） |
| 快照 `game_date` 去重 | **1 个值：2026-07-14（148,070/148,070 全部相同）** |
| canonical 行 | 54,570 |
| canonical 覆盖球员 | 54,570（**每名球员恰好 1 行**） |
| canonical 状态 | resolved 10,669 / needs_review 43,901 |
| 发展榜单可分析球员 | **0** |
| 导入任务 | 4: 1,500 人（fmsuperscout）/ 6: 48,116 / 7: 48,089 / 8/9: 50,365（fm27_live_reader），全部 `game_date=2026-07-14` |
| capture_runs | 0 |

初步根因（待 V4.2.2 用审计脚本正式确认）：

1. `build_canonicals` 按 `(player_instance, game_date)` 分组，所有快照共用同一个游戏日期，
   因此每名球员只有 **1 个 canonical 观测点**。
2. `observed_at` 是**现实采集时间**（2026-11-18/19/20），跨越多个导入任务，但**不是游戏日期**。
3. 因此“历史快照 148,070 条”并不等于“2 个以上有效时间点”；按现有规则不能把采集时间
   冒充游戏时间，发展分析为 0 是数据口径正确的表现，而不是计算 bug。

需要区分两种可能，V4.2.2 必须查清：

- **A（数据限制）**：FM 内存档确实停在 2026-07-14，多次扫描只是同一游戏日的重复观测；
- **B（日期来源缺陷）**：存档内游戏日期已经推进，但 Reader/导入链路仍上报旧日期。

区分方法：检查 `scan.game_date` 的派生路径与 `capture_runs`（当前为 0，说明该存档未走
自动捕获流程），并用真实 FM27 会话验证（`BLOCKED_PENDING_REAL_FM27`）。

## 6. Windows 桌面构建与安装包

- 构建入口：`scripts/build-installer.ps1`（前端 `npm run build` → PyInstaller 打包
  `desktop-shell/main.py` 为本地服务 → 复用 `release-assets/live-reader` → electron-builder NSIS）。
- 产物：`release/ScoutMind-FM27-Setup-x64.exe`。
- 桌面应用版本：`desktop/package.json` = `1.0.0`。
- 当前交付目录 `C:\Users\hukun\Desktop\安装包`：
  - `ScoutMind-FM27-Setup-x64.exe`（171,207,755 字节，2026-11-28 23:09）
  - `SHA256SUMS.txt`、`安装说明.md`（2026-11-28 23:10）
- `release/` 与 `backend-dist/` 当前不存在（上次构建产物已清理）。

V4.2.3 需要重建安装包并替换该目录旧文件（含校验和与说明），并按任务书做安装/覆盖升级
与真实 FM27 闭环验收（无真实环境时标 `BLOCKED_PENDING_REAL_FM27`）。

## 7. 需要真实环境或用户确认的项

| 项目 | 状态 | 说明 |
|---|---|---|
| PostgreSQL 16 迁移 | `NOT_RUN`（本地） | 依赖 CI `postgres-migrations` job 或本地 PG 实例 |
| 真实 FM27 连接 / 扫描 / 日期推进 | `BLOCKED_PENDING_REAL_FM27` | 需要用户在 FM27 中运行存档并启动 Reader |
| Windows 全新安装 / 覆盖升级 | 待 V4.2.3 | 可在本机执行安装器，但“真实用户机”无法自动验证 |
| 真实转会数据分类 | `BLOCKED_PENDING_REAL_FM27` | 当前真实库转会记录 0 条 |

## 8. 本轮修改涉及的文件（V4.2.1 阶段）

- `backend/tests/test_v332_07_migration_roundtrip.py`（HEAD 常量 + 注释）
- `backend/tests/test_v332_08_migration_roundtrip.py`（HEAD 常量 + 注释）
- `backend/tests/test_v421_migration_head_sync.py`（新增：head 同步守卫 + downgrade 存在性）
- `frontend/tests/e2e/v4.0-03-players.spec.ts`（CA 下限筛选回归加固）
- `docs/v4.2.1/BASELINE-REPORT.md`、`docs/v4.2.1/V4.2.1-CI-REPORT.md`（本阶段文档）
