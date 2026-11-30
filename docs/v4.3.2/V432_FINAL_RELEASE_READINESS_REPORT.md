# V4.3.2 最终发布准备报告

- 日期：2026-11-30
- 分支：`feature/v4.3.2`（基于 `origin/main` @ `c3efc46`，PR #43 合并后）
- 迁移 head：`c0d1e2f3a4b5`
- 结论：**自动化发布候选（Release Candidate）**。代码、迁移、后端/前端/.NET 自动化验证通过；
  真实 FM27 环境相关项仍为 `BLOCKED`，PostgreSQL 16 与三档分辨率人工走查为 `NOT_RUN`。
  不把「自动化通过」写成「真实游戏验收通过」。

## 1. 交付范围

| 阶段 | 交付 | 状态 |
| --- | --- | --- |
| Phase 0 | 架构审计、技术债、执行计划 | PASS |
| Phase 1 | 统一上下文、Agent 任务隔离、九段式总监 | PASS |
| Phase 2 | 引援需求、七维适配、续约方案 | PASS |
| Phase 3 | 跨赛季市场知识与统一 API | PASS |
| Phase 4 | 角色、发展、合同风险、阵容风险中心 | PASS |
| Phase 5 | 九段式 UI、任务状态、首页入口 | PASS |
| Phase 6 | 可信度 8 状态、修复审计与回滚 | PASS |
| Phase 7 | 索引、迁移往返、轻量上下文 | PASS |
| Phase 8 | 全量测试、十场景、文档、发布准备 | PASS（真实环境项见 §7） |

## 2. 代码与架构变更

### 2.1 新增服务

| 文件 | 职责 |
| --- | --- |
| `backend/app/services/club_context.py` | 身份/数据版本、统一上下文 |
| `backend/app/services/director_brief.py` | 九段式结论 |
| `backend/app/services/recruitment_needs.py` | 阵容自动引援需求 |
| `backend/app/services/transfer_fit.py` | 七维适配、续约方案 |
| `backend/app/services/squad_development.py` | 角色、发展、合同/阵容风险 |
| `backend/app/services/data_trust.py` | 8 状态可信度、修复审计与回滚 |

### 2.2 新增/修改 API

`/context/current`、`/director/brief`、`/recruitment/needs`、`/transfer/fit/{id}`、
`/transfer/renewal/{id}`、`/squad/roles`、`/squad/risk-center`、`/development/plan`、
`/market/knowledge`、`/data-quality/trust-v2`、`/data-quality/repairs/*`。

任务状态新增 `stale_context`；`/agent/tasks` 快照新增 `context` 字段。

### 2.3 前端

- `DirectorBrief.vue`：九段式工作台（证据折叠、置信度、gaps、加载/错误/空态）。
- `AgentTaskPanel`：`stale_context` → 「上下文已变化」warning。
- `api/director.ts`、`types/director.ts`：`DirectorBrief` 契约。

## 3. 数据库

| 迁移 | 内容 |
| --- | --- |
| `a8b9c0d1e2f3` | `agent_tasks` 上下文列 + `(fm_save_id, context_version)` 索引 |
| `b9c0d1e2f3a4` | `data_repair_records` 审计表 + 索引 |
| `c0d1e2f3a4b5` | `transfer_history (fm_save_id, season, status)`、`agent_tasks (fm_save_id, status)` |

SQLite 往返：

```text
alembic upgrade head
alembic downgrade f7a8b9c0d1e2
alembic upgrade head
alembic current  -> c0d1e2f3a4b5
```

结果 PASS（独立临时库，未触碰真实存档）。

## 4. 十个真实业务场景（自动化）

文件：`backend/tests/test_v432_release_scenarios.py`（10/10 PASS）。

| # | 场景 | 断言要点 |
| --- | --- | --- |
| A | 空存档 | 俱乐部 unknown、brief 置信度 none、需求不可用，不补 0 |
| B | 导入存档 | 俱乐部/赛季/九段真实数据 |
| C | A→B 切换 | 旧任务 `stale_context`，不写当前 AiReport |
| D | 预算未知/已知 | 财务适配 unknown → 有值 |
| E | 合同到期 | 风险中心 critical；续约成本差 unknown |
| F | 历史市场 | 历史参考标注、not_a_quote、分位存在 |
| G | CA>PA 冲突 | conflict 报告，不进入自动修复 |
| H | 脏姓名修复 | 应用 → 审计 → 回滚 |
| I | 新数据后诊断 | 基线从 fresh 变 stale |
| J | 正常任务 | completed 且写入 AiReport |

## 5. 测试矩阵

| 层 | 命令 | 结果 |
| --- | --- | --- |
| 后端全量 | `python -m pytest -q` | **1012 collected / 1008 passed / 4 skipped / 0 failed** |
| 迁移 head 守卫 | `pytest tests/test_v421_migration_head_sync.py` | PASS |
| 迁移往返 | `pytest tests/test_v332_07_migration_roundtrip.py tests/test_v332_08_migration_roundtrip.py` | PASS |
| 前端构建 | `npm run build` | PASS |
| 前端类型 | `npx vue-tsc --noEmit` | PASS |
| Playwright | `npx playwright test` | **154 passed** |
| .NET | `dotnet build ScoutMind.sln -c Release` | PASS |
| SQLite 升降级 | `alembic upgrade/downgrade/upgrade` | PASS |

新增后端测试 39 项：Phase 1 8、Phase 2 6、Phase 3 4、Phase 4 5、Phase 6 6（1 跳过）、Phase 8 10。
4 个跳过：3 个既有环境跳过 + 1 个「空姓名被导入引擎拦截」的条件跳过（原因已记录，不是失败）。

## 6. 文档更新

- 12 份 `docs/v4.3.2/V432_*.md`（含本文件与执行追踪）。
- `README.md`、`CHANGELOG.md`、`ROADMAP.md`。
- `docs/API.md`（任务状态 + 18 节新端点）。
- `docs/DATA_MODEL.md`（新列/新表/新索引，head）。
- `docs/FM27-COMPATIBILITY.md`（V4.3.2 Reader 协议未变说明）。

## 7. BLOCKED / NOT_RUN（不得视为通过）

| 项 | 状态 | 原因 |
| --- | --- | --- |
| 真实 FM27 经理身份读取 | BLOCKED | 无真实游戏环境 |
| 真实 A→B→A 操作与截图 | BLOCKED | 无真实游戏环境；仅有自动化隔离验证 |
| 真实转会写入/报价 | BLOCKED | 产品规则禁止自动写入；无真实存档 |
| 真实脏数据样本修复 | BLOCKED | 无真实异常库 |
| 伤病/停赛字段 | PARTIAL | Reader 未提供，保持 unknown |
| PostgreSQL 16 迁移 | NOT_RUN（本地） | 本地无 PG；依赖 CI `postgres-migrations` |
| 10 万级球员压测 | NOT_RUN | 无大数据样本，不伪造耗时 |
| 1920/1600/1366 人工视觉走查 | NOT_RUN | 无逐像素评审环境 |
| 真实界面中文姓名抽查 | NOT_RUN | 需真实游戏与人工核对 |

## 8. 风险与回滚

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| 上下文版本口径变化导致任务误判 stale | 任务需重跑 | 仅身份信号参与；旧任务无版本不判定 |
| 旧任务报告被当作当前结论 | 决策错误 | `stale_context` + 不写当前 AiReport |
| 自动修复覆盖人工修改 | 数据丢失 | 窄规则 + 审计 + 回滚前值校验 |
| 新索引导致迁移失败 | 升级阻塞 | 已验证不会重复创建；迁移可回滚 |
| 前端 mock 空数据崩溃 | 页面白屏 | 可选链与默认值；新增 e2e 覆盖 |

回滚顺序：先回滚应用版本，再 `alembic downgrade f7a8b9c0d1e2`（会移除 V4.3.2 三张迁移的变更）。
`data_repair_records` 被删除前应先导出审计（如需要保留）。

## 9. 发布检查清单

- [x] 后端全量测试通过（1012 / 1008 passed / 4 skipped）
- [x] 前端 build + vue-tsc 通过
- [x] Playwright 154 通过
- [x] .NET Release 构建通过
- [x] SQLite 升级/降级/再升级通过
- [x] 十个业务场景自动化通过
- [x] 迁移 head 常量同步
- [x] 文档更新
- [ ] 真实 FM27 A→B→A（BLOCKED）
- [ ] PostgreSQL 16 CI 验证（等待 CI）
- [ ] 三档分辨率人工视觉走查（NOT_RUN）
- [ ] 真实界面中文姓名抽查（NOT_RUN）

## 10. 发布建议

可以作为 **V4.3.2 Release Candidate** 推送分支并创建 PR，由 CI 完成 PostgreSQL 16 迁移与完整回归后再决定是否正式发布。
在真实 FM27 环境完成 A→B→A 与界面走查前，不应在发布说明中宣称「真实游戏全量验证通过」。
