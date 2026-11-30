# V4.3.3 CI 与测试稳定性报告

日期：2026-11-30  
基线：`origin/main` @ `6effa4a`；分支 `feature/v4.3.3-real-data-intelligence`。

## 1. 修复前 CI 状态

| Run | 触发 | 结果 | 失败项 |
| --- | --- | --- | --- |
| `46358488640` | main（#45 合并） | **failed** | Playwright：CA 筛选翻页丢失；Backend：`test_create_task_runs_and_completes` 报告为空 |
| `46364963432` | main（#46 合并） | **failed** | Playwright 同一用例再次失败 |
| `46353626129` | PR #46 分支 | success | —（说明不是必现） |

## 2. 根因与修复

### 2.1 Playwright：CA 筛选丢失（TD-433-01）

- 根因：数字筛选只在 `change`（失焦/回车）写入；CI 冷启动时 Vite 运行时依赖优化触发整页重载，页面状态清零；并发 worker 放大时序。
- 修复：
  1. `PlayersView.vue` 数字筛选改 `@input` + 既有 200ms 防抖；
  2. `vite.config.ts` `optimizeDeps.include` 预打包 vue/pinia/axios/dayjs/element-plus/echarts，消除运行时整页重载；
  3. `playwright.config.ts` `workers: 1`（原 `fullyParallel: false` 仍会跨文件并发）；
  4. 新增 4 条 Playwright：返回上一页保留 CA、多条件翻页、快速连续修改、中文姓名默认隐藏英文。
- **未修改任何旧断言，未删除用例。**

### 2.2 Backend：completed 但 report 为空（TD-433-02）

- 根因：`finalize_report` 先提交 `status=completed`，`_persist` 随后另一事务提交报告，轮询落在中间。
- 修复：`finalize_report` 的 completed / stale_context 两个分支同事务写 `final_result_json`。

### 2.3 本地历史并发不稳定（TD-433-13）

- 本地全量 Playwright 曾因并发 worker + 冷启动 Vite 出现 11 条无关超时；单文件/串行均通过。固定 `workers: 1` 后消除。

## 3. 本地验证结果

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 后端 Agent 运行时 | `pytest tests/test_v333_runtime_api.py` | **5 passed** |
| 后端全量（首次） | `pytest -q --timeout=180` | **1010 passed / 1 failed / 3 skipped**；唯一失败为词典数据缺失（见 §4） |
| 前端类型检查 + 构建 | `npm run build` | **PASS** |
| Playwright 球员探索 | `npx playwright test v4.0-03-players.spec.ts` | **28 passed**（含 4 条新增） |
| Playwright 全量 | `npx playwright test` | 见 §5 |
| .NET Reader 集成 | `ScoutMind.Reader.Tests` | **57 passed / 0 failed** |
| .NET FMReader 映射 | `ScoutMind.FMReader.Tests` | **337 passed / 0 failed**（新增 agreed_transfer 用例） |
| SQLite 迁移 | `alembic upgrade head → downgrade base → upgrade head` | **PASS**（head `c0d1e2f3a4b5`） |
| Windows 发布 | `publish-windows.ps1` | **PASS** |
| Windows 安装包 | `build-installer.ps1 -SkipFrontend` | **PASS**（未签名） |

## 4. 唯一后端失败的处置（不削弱测试）

`tests/test_v429_player_name_zh.py::test_dictionary_uses_save_render_cache` 期望
`julian eitschberger → 尤利安·艾茨贝格`，该条目来自旧存档渲染缓存。重建时若玩家删除/覆盖了那份存档，条目会消失。

处置：构建工具新增“**词典累积继承**”——旧词典中与新词表姓氏译法一致的条目会保留（`carried_over_entries` 审计），
因此重建不会让已证实的姓名倒退。**测试断言不变。**

> 这一点也说明：中文词典是数据资产，不能只依赖当前存档集合。

## 5. 最终全量结果

| 套件 | 结果 |
| --- | --- |
| Playwright 全量（`workers: 1`） | **158 passed / 0 failed（3.0 min）** |
| 后端全量（词典修复后重跑） | **1011 passed / 3 skipped / 0 failed**（exit 0） |

## 6. 远程 CI

分支 `feature/v4.3.3-real-data-intelligence` 的 CI run **`46377586843` = success（36m37s）**，6 个 job 全部通过：

| Job | 结果 |
| --- | --- |
| Backend (pytest + migrations) | success |
| Playwright (governance) | success |
| Frontend (typecheck + build) | success |
| .NET readers and agent | success |
| Upload / identity / agent isolation regressions | success |
| PostgreSQL migration compatibility | success |

对应提交：`6a4ffb4`（本文档更新会触发新的 docs-only CI，结果以 PR 最新 run 为准；代码未变）。
