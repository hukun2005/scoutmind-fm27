# V4.3.3 执行跟踪

版本目标：真实数据源突破 + 历史转会读取 + 中文姓名定位 + 经理俱乐部身份 + CI 修复 + 发布稳定性。  
分支：`feature/v4.3.3-real-data-intelligence`（基于 `origin/main` @ `6effa4a`）。  
最后更新：2026-11-30。

## 阶段状态总览

| Phase | 内容 | 状态 | 证据/产出 |
| --- | --- | --- | --- |
| 0 | 仓库审计与计划 | PASS | 本文件 + `V433_ARCHITECTURE_AUDIT.md` + `V433_TECH_DEBT_REGISTER.md` |
| 1 | CI / Playwright 回归 | PASS | 修复 TD-433-01/02/13；`V433_CI_STABILITY_REPORT.md`；远程 CI `46377586843` 全绿 |
| 2 | 历史转会数据源 | BLOCKED（历史）/ PARTIAL（pending 接入） | `V433_HISTORICAL_TRANSFER_SOURCE_RESEARCH.md` |
| 3 | 中文姓名来源 | PARTIAL | `V433_CHINESE_NAME_SOURCE_REPORT.md`；真实重建 38.60% / 37.30% |
| 4 | 经理 / 俱乐部身份 | PASS（代码+模拟） | `V433_MANAGER_CLUB_IDENTITY_REPORT.md`；真实埃弗顿俱乐部 BLOCKED |
| 5 | AI 总监闭环 | PARTIAL | `V433_AI_SPORTING_DIRECTOR_REPORT.md`；LLM live 已用 `glm-4-flash` 联调通过 |
| 6 | 智能转会决策 | PARTIAL | `V433_TRANSFER_DECISION_REPORT.md` |
| 7 | 数据质量与可信度 | PASS（规则/审计） | `V433_DATA_QUALITY_AND_TRUST_REPORT.md` |
| 8 | 性能与数据库 | PARTIAL | `V433_PERFORMANCE_DATABASE_REPORT.md`；18.6k/74.5k 实测，10k/30k/100k NOT_RUN |
| 9 | UI/UX 收口 | PARTIAL | `V433_UI_UX_REPORT.md` |
| 10 | 完整系统测试 | 见最终报告 | 后端全量 / Playwright / .NET / 迁移 |
| 11 | Windows 发布准备 | PARTIAL | `V433_WINDOWS_RELEASE_READINESS.md`；安装包已构建未签名，安装验证 NOT_RUN |

状态口径：`PASS` / `PARTIAL` / `FAIL` / `NOT_RUN` / `BLOCKED` / `SIMULATED`。`SIMULATED` 不计入真实环境验收。

## Phase 1-3 变更清单

| 文件 | 变更 |
| --- | --- |
| `frontend/src/views/PlayersView.vue` | 数字筛选（年龄、CA、PA、身价、周薪）由 `@change` 改为 `@input`，依赖既有 200ms 防抖 |
| `frontend/vite.config.ts` | `optimizeDeps.include` 预打包 vue/pinia/axios/dayjs/element-plus/echarts，消除开发服务器运行时依赖优化导致的整页重载 |
| `frontend/playwright.config.ts` | `workers: 1`，避免冷启动并发争抢导致无关超时 |
| `frontend/tests/e2e/v4.0-03-players.spec.ts` | 新增：返回上一页保留 CA 下限；多条件翻页保留；快速连续修改只提交最终值；中文姓名默认隐藏英文 |
| `backend/app/agent_runtime/nodes.py` | `finalize_report` 在 completed / stale_context 两个分支同事务写入 `final_result_json` |
| `live-reader/ScoutMind.FMReader/Integration/UpstreamDumpMapper.cs` | `transferTo/transferDate` → `agreed_transfer`，历史 `transfers` 仍为空 |
| `live-reader/tests/ScoutMind.FMReader.Tests/MapperTests.cs` | 新增“pending 不进入历史数组”用例 |
| `tools/build_player_names_zh.py` | 可移植、双目录、审计、非球员/歧义过滤、词典继承、备份与原子写入 |
| `backend/app/localization/data/player_names_zh.json.gz` | 真实重建：exact 6,259（含 1,556 继承） |
| `frontend/src/{components/PlayerName.vue,PlayerDetailDrawer.vue}`、`views/{PlayerDetailView,CompareView}.vue`、`utils/format.ts` | 默认只显示中文，详情显式 `show-original` |

## 本地验证结果

| 检查 | 结果 | 备注 |
| --- | --- | --- |
| `pytest tests/test_v333_runtime_api.py` | 5 passed | 覆盖原 CI 失败用例 |
| `pytest tests/test_v429_player_name_zh.py tests/test_v431_identity_and_diagnostics.py` | 24 passed | 词典修复后 |
| `pytest`（全量 1014，修复前） | 1010 passed / 1 failed / 3 skipped | 唯一失败为词典条目缺失，已用“继承”修复 |
| `pytest`（全量最终） | **1011 passed / 3 skipped / 0 failed** | exit 0 |
| `npm run build`（vue-tsc + vite build） | PASS | |
| Playwright 全量（串行） | **158 passed** | 3.0 min |
| .NET Reader | **57 passed** | |
| .NET FMReader | **337 passed** | |
| SQLite 迁移 up→down→up | PASS | head `c0d1e2f3a4b5` |
| PostgreSQL 迁移 | NOT_RUN（本地） | CI `postgres-migrations` job 覆盖 |
| Windows 发布 / 安装包 | PASS / PASS（未签名） | 172.4 MB |

## 待决事项

- 远程 CI 结果以 push 后 GitHub Actions 为准，不在本地虚报。
- 历史转会、真实埃弗顿俱乐部身份：证据不足，标记 BLOCKED；LLM 已于 2026-11-30 完成真实联调（见 AI 总监报告）。
