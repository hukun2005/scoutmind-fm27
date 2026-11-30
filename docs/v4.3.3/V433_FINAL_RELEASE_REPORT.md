# V4.3.3 最终发布报告

版本：**V4.3.3 Real Data Intelligence and Stability**  
日期：2026-11-30  
分支：`feature/v4.3.3-real-data-intelligence`（基于 `origin/main` @ `6effa4a`）  
结论：**可以进入真实游戏测试与代码评审；历史转会与若干真实环境项未完成，已逐项标注。**

## 1. 交付物（13 份）

| # | 文档 | 状态 |
| --- | --- | --- |
| 1 | `V433_ARCHITECTURE_AUDIT.md` | PASS |
| 2 | `V433_TECH_DEBT_REGISTER.md` | PASS |
| 3 | `V433_EXECUTION_TRACKER.md` | PASS |
| 4 | `V433_CI_STABILITY_REPORT.md` | PASS（远程 CI 以 push 后为准） |
| 5 | `V433_HISTORICAL_TRANSFER_SOURCE_RESEARCH.md` | BLOCKED（历史）/ PARTIAL（pending） |
| 6 | `V433_CHINESE_NAME_SOURCE_REPORT.md` | PARTIAL（来源 PASS，覆盖 39.36%/38.54%） |
| 7 | `V433_MANAGER_CLUB_IDENTITY_REPORT.md` | PASS（代码/自动化） |
| 8 | `V433_AI_SPORTING_DIRECTOR_REPORT.md` | PARTIAL（结构与证据 PASS；LLM live 已联调 PASS） |
| 9 | `V433_TRANSFER_DECISION_REPORT.md` | PARTIAL（历史数据 BLOCKED） |
| 10 | `V433_DATA_QUALITY_AND_TRUST_REPORT.md` | PASS（规则/审计） |
| 11 | `V433_PERFORMANCE_DATABASE_REPORT.md` | PARTIAL（18.6k/74.5k 实测） |
| 12 | `V433_UI_UX_REPORT.md` | PARTIAL |
| 13 | `V433_WINDOWS_RELEASE_READINESS.md` + 本报告 | PARTIAL（安装验证 NOT_RUN） |

## 2. 本轮实际改动

| 文件 | 改动 |
| --- | --- |
| `frontend/src/views/PlayersView.vue` | 数字筛选 `@input` + 防抖 |
| `frontend/vite.config.ts` | 预打包大依赖，消除运行时整页重载 |
| `frontend/playwright.config.ts` | `workers: 1` |
| `frontend/tests/e2e/v4.0-03-players.spec.ts` | +4 用例（筛选保留 ×3、中文优先 ×1） |
| `backend/app/agent_runtime/nodes.py` | 终止状态与报告同事务 |
| `live-reader/.../UpstreamDumpMapper.cs` | `transferTo/transferDate` → `agreed_transfer` |
| `live-reader/tests/.../MapperTests.cs` | +1 用例（pending 不进历史） |
| `frontend/src/components/PlayerName.vue` 等 5 个前端文件 | 中文优先默认、详情显示英文 |
| `tools/build_player_names_zh.py` | 可移植、双目录、审计、过滤、继承、备份/原子写 |
| `tools/benchmark_v433_players.py` | 新增只读压测 |
| `backend/app/localization/data/player_names_zh.json.gz` | 真实重建（6,259 exact / 230,146 shared） |
| `docs/v4.3.3/*` + README/CHANGELOG/ROADMAP/.gitignore | 文档与忽略规则 |

## 3. 测试证据

| 套件 | 结果 | 备注 |
| --- | --- | --- |
| 后端全量 | **见 §3.1** | 1014 collected；`--timeout=180` |
| Agent 运行时 | 5 passed | 原 CI 失败用例 |
| 词典相关后端 | 24 passed | `test_v429_player_name_zh.py`、`test_v431_identity_and_diagnostics.py` |
| Playwright 全量 | **158 passed**（3.0 min） | `workers: 1` |
| .NET Reader 集成 | 57 passed | |
| .NET FMReader 映射 | 337 passed | 新增 agreed_transfer |
| SQLite 迁移 | upgrade→downgrade→upgrade PASS | head `c0d1e2f3a4b5` |
| PostgreSQL 迁移 | **NOT_RUN（本地）** | 交由 CI |
| 前端类型检查 + 构建 | PASS | |
| 远程 CI（6 jobs） | **success**（run `46377586843`，36m37s） | Backend / Playwright / Frontend / .NET / 隔离回归 / PostgreSQL 全绿 |
| 真实 LLM 联调 | **PASS**（2026-11-30） | 智谱 GLM `glm-4-flash`；直连 200 + Agent 任务 `mode=llm-planned` |
| Windows 发布 / 安装包 | PASS / PASS（未签名） | 172.4 MB |

### 3.1 后端全量最终结果

`pytest -q --timeout=180 --timeout-method=thread` → **exit 0：1011 passed / 3 skipped / 0 failed**（1014 collected）。
首轮曾出现 1 条失败（`test_dictionary_uses_save_render_cache`，词典条目随存档删除而缺失），通过“词典继承”机制修复且断言未改。

## 4. 15 个真实业务场景核对

| # | 场景 | 状态 | 证据 |
| --- | --- | --- | --- |
| 1 | 导入新存档 | PASS（自动化） / VERIFIED（V4.3.2 真实存档） | importer 测试；save 2/3 |
| 2 | 查询真实球员列表 | **VERIFIED** | 74,507 / 18,614 真实数据；压测报告 |
| 3 | 中文缺失回退英文 | PASS | `test_v429_player_name_zh.py`；前端 `playerDisplayName` |
| 4 | 中文/英文搜索同一球员 | PASS | `test_chinese_query_matches_localized_name` |
| 5 | 货币切换 | PASS | `v4.3-currency` Playwright；`utils/currency.ts` |
| 6 | 未知数据不显示 0 | PASS | 后端 missing 测试；前端“—” |
| 7 | 历史转会导入（有数据） | PASS（自动化） / **BLOCKED（真实）** | importer 测试；上游无历史数据 |
| 8 | 历史缺失明确标注 | PASS | `not_a_quote=true`；总监简报 gaps |
| 9 | 已达成 vs 已完成 | PASS | C# mapper + `test_agreed_transfer_is_not_counted_as_completed` |
| 10 | 经理占位 ID | PASS | Reader/back-end 双重拒绝 |
| 11 | myClub 缺失不猜 | PASS | 俱乐部身份测试 |
| 12 | A→B 更换俱乐部 | PASS | `test_v43_manager_career.py` |
| 13 | B→A 返回俱乐部 | PASS | 同上 |
| 14 | A→B→A | PASS（自动化 + V4.3.2 真实） | |
| 15 | Reader 断开/重连 | PASS | `VerifiedLifecycleTests`、Reader 57/57 |

## 5. 明确未完成 / 限制

| 项目 | 状态 | 原因 |
| --- | --- | --- |
| 历史已完成转会 | BLOCKED | 上游只扫 AGREED；存档/运行时无可验证布局 |
| 真实埃弗顿俱乐部阵容 | BLOCKED | 上游 `versionOk=false` 时 `club=null` |
| 干净 Windows 安装/升级/卸载 | NOT_RUN | 无干净虚拟机 |
| 代码签名 | 未签名 | 无证书 |
| PostgreSQL 迁移（本地） | NOT_RUN | 交由 CI |
| 10k/30k/100k 性能 | NOT_RUN | 仅真实 18.6k/74.5k |
| 中文 100% 覆盖 | BLOCKED（设计） | 缺失回退英文，不翻译 |
| 第二台机器构建词典 | NOT_RUN | 已自动检测 + 参数化 |

## 6. 合并建议

1. 先跑 GitHub Actions；以远程 6 个 job 全绿为准。
2. 在真实游戏中重点验证：筛选翻页/排序、中文姓名显示与详情英文、转会页 pending 不显示为已完成。
3. 历史转会需求待用户提供含真实历史数据的导出后再开工；不要为了“有数据”而读取未验证偏移。
4. 安装包仅限内部测试，签名与干净安装验证后再对外。

## 7. PR

PR 标题：**V4.3.3 Real Data Intelligence and Stability**  
PR 描述包含：变更摘要、测试证据、BLOCKED/NOT_RUN 清单、风险与回滚方式（前端筛选与词典数据可独立回滚）。
