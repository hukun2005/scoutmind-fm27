# V4.2 P0 — 工程盘点与当前版本基线

> 状态口径：PASS / PARTIAL / FAIL / NOT_RUN / BLOCKED。没有真实证据不写 PASS。
> 本报告只做只读盘点，未修改任何业务代码。

## 1. 基线版本

| 项目 | 值 |
| --- | --- |
| 仓库 | `https://github.com/hukun2005/scoutmind-fm27` |
| 基线 commit | `8e78b1d` — Merge pull request #40 from hukun2005/feature/v4.0-05-premium-light |
| 基线分支 | `origin/main` |
| 开发 worktree | `C:\Users\hukun\Desktop\FM27-v4-2` |
| 开发分支 | `feature/v4.2-intelligent-workspace`（基于 `origin/main` 新建，未直接在 main 开发） |
| 依赖 | `frontend/node_modules` 通过 junction 复用 `FM27-v4-05`，未改动共享目录 |
| 工作区状态 | 干净（worktree 新建后仅计划新增 `docs/v4.2/`） |

### 开放 PR 检查

`gh pr list --state open` 返回 11 个历史 PR：

| PR | 分支 | 与 main 关系 | 处理 |
| --- | --- | --- | --- |
| #37 | feature/v4.0-05-premium-light | 已合并（#39/#40） | 陈旧，不重复合并 |
| #36 | feature/v4.0-04-brand-tag-system | 已合并 | 陈旧 |
| #34 | feature/v3.3.3-02-performance-optimization | **未合并** | 含性能改造，本次不擅自合并，P10 只做本分支内优化 |
| #33 | feature/v3.3.3-01-langgraph-runtime | **未合并** | AI 运行时，本次不改 |
| #25 / #20 / #6 / #5 / #4 / #3 / #2 | 早期版本线 | 历史分支 | 仅记录，不触碰 |

结论：**不存在与本任务冲突的未合并 UI 工作**；#34 的未合并性能改造与本任务 P10 范围有重叠，必须在报告中如实注明，不得将其成果冒充为本次优化。

## 2. 现有路由与业务页面（21 条）

来源：`frontend/src/router/index.ts`。

| 路径 | 名称 | 视图 | 主 API 模块 |
| --- | --- | --- | --- |
| `/` | overview | DashboardView.vue | analytics, datahub, imports, players, recruitment, squad, transfers |
| `/players` | players | PlayersView.vue | players, clubs, watchlist |
| `/players/:id` | player-detail | PlayerDetailView.vue | players, status, scouting, transfers, watchlist |
| `/compare` | compare | CompareView.vue | players, search |
| `/watchlist` | watchlist | WatchlistView.vue | watchlist |
| `/squad` | squad | SquadView.vue | squad, clubResolution |
| `/scouting` | scouting | ScoutingView.vue | scouting, clubs |
| `/recruitment` | recruitment | RecruitmentView.vue | recruitment, watchlist |
| `/development` | development | DevelopmentView.vue | development |
| `/performance` | performance | PerformanceView.vue | performance |
| `/transfers` | transfers | TransfersView.vue | transfers, clubs, deals, status |
| `/agent` | agent | AgentView.vue | agent, watchlist |
| `/director` | director | DirectorView.vue | director, watchlist |
| `/transfer-director` | transfer-director | TransferDirectorView.vue | transferDirector, transferLearning, players, transfers |
| `/identity` | identity | IdentityResolutionView.vue | identity |
| `/identity-center` | identity-center | PlayerIdentityCenterView.vue | identityCenter |
| `/save-identity` | save-identity | SaveIdentityView.vue | saveIdentity, imports |
| `/unresolved` | unresolved | UnresolvedPlayerView.vue | unresolved |
| `/data` | data | DataView.vue | datahub, analytics, imports, fmscout, status, clubResolution, saves, system |
| `/governance` | governance | GovernanceView.vue | governance |
| `/settings` | settings | SettingsView.vue | bootstrap, datahub |

API 层共 31 个模块（`frontend/src/api/`），Pinia store 5 个：`compare`、`onboarding`、`players`、`session`、`transfers`。

## 3. 现有通用状态组件

| 组件 | 能力 | 缺口 |
| --- | --- | --- |
| `components/EmptyState.vue` | `title` + `description/hint`，`variant: empty/error/insufficient`，`compact`，默认插槽放操作 | 无 `no-data / filtered-empty` 语义区分；全部为虚线边框样式；无「下一步」结构 |
| `components/ErrorState.vue` | 包装 `EmptyState variant=error`，展示 `ApiError` code/HTTP 状态，`@retry` | 无「保留已加载数据」约定，由调用页面自行决定 |
| `components/LoadingBlock.vue` | `el-skeleton` 骨架 + 可访问 label | 无超时提示、无「正在执行的任务」描述 |
| `OnboardingPanel.vue` / `DemoBanner.vue` | 首次引导 / 演示数据标记 | 仅部分页面使用 |
| `InsightPanel.vue` / `StatStrip.vue` / `StatHeader.vue` | 结论面板与紧凑指标条（V4.1 引入） | 未被所有核心页统一采用 |

结论：**没有统一的 DataState 容器**，也没有把「加载 / 无数据 / 数据不足 / 筛选无结果 / 错误」作为一等状态建模。多数页面用 `loading/error/数组长度` 三元判断，存在错误与空数据混用风险。

## 4. 各核心页面数据状态与首屏现状

### 4.1 阵容分析 `SquadView.vue`

- 状态：`overview / profiles / loading / error` 四个 ref（L46-51）。
- 加载：`onMounted` **串行** `loadProfiles → loadUserClub → searchClubOptions('') → load()`（L487-492），任一前置慢会推迟首屏。
- 模板：`ErrorState` → `LoadingBlock` → `EmptyState` → 正文（L509-519）。
- 空状态原因区分较好：`noClubReason / depthEmpty / wageEmpty / successionEmpty`（L115-120）已能说明「无本队 / 无位置代码 / 无工资 / 无 29+ 球员」。
- 首屏结构：概览 → AI 阵容诊断 → 补强优先级 → 位置深度 → 重点球员 → 折叠高级分析；方向符合任务书 P2，但仍以指标卡片为主，缺「最需要解决的问题」单点结论。
- 缺口：无 `filtered-empty`（本页无筛选）、无超时提示。

### 4.2 球员发展 `DevelopmentView.vue`

- 状态：`board / boardLoading / boardError` + `profile / profileLoading / profileError`（L30-38）。
- 加载：`loadBoard()` → `getDevelopmentBoard(saveId, 30, minAge)`，随后**串行** `select(board[0]) → loadProfile`（L137-154）。
- 模板：`ErrorState` 短路 → `LoadingBlock`（`board.length===0` 时）→ `DataTable`（空状态文案写死「需要至少两次扫描」）；详情区 `EmptyState`「选择一名球员」（L283-287）。
- 缺口：无「当前可用快照数量 / 数据不足」显式状态；空文案未区分「无球员」与「快照不足 2 个」；无同步数据入口按钮。
- **已知性能问题（根因已定位）**：`backend/app/analytics/development.py::development_board`（L114-160）先全量拉取该存档全部快照（L123-128），再对每个球员调用 `growth_profile`（L136）；`growth_profile` 内部至少再查 canonical 快照、位置、属性、属性趋势（L51-55、L383-429、L499-535），构成典型 **N+1**，在 54,570 球员的真实库上超过 60 秒不返回。

### 4.3 表现分析 `PerformanceView.vue`

- 状态：`board / boardLoading / boardError` + `profile / profileLoading / profileError` + `spec`（L41-52）。
- 加载：`onMounted` 先 `await getPerformanceMetrics()` 再 `loadBoard()`（L157-164），**串行**且 metrics 失败被静默。
- 模板：`ErrorState` → `LoadingBlock` → `DataTable`（空文案「导入带有 statistics 块的扫描数据」）；详情区 `EmptyState`「选择一名球员」；趋势不可用时 `EmptyState` 带 `profile.trend.reason`。
- 优点：缺失统计显示 `EMPTY`，样本不足提示「需要至少 5 名同位置且有统计的球员」（L243-245）。
- 缺口：首屏无「可分析球员数量 / 统计覆盖」结论；无筛选无结果状态；无同步数据入口。

### 4.4 引援中心 `RecruitmentView.vue`（约 892 行）

- API：`searchRecruitment`、`getHiddenValue`、shortlists 系列。`onMounted` 并行发起 3 个请求（L396-404）。
- 状态：`loading / error / searched` 独立；模板 `ErrorState v-if=error` 在 `SectionCard` 外层短路，`EmptyState v-else-if=searched` 区分「未搜索」与「搜索无结果」。
- 首屏：PageHeader → InsightPanel 结论（含下一步）→ StatStrip 6 项 → 优先机会前 3 名 → 筛选控制台。
- 优点：候选卡展示评分覆盖率、强项、风险、成本来源 basis；`grade=insufficient` 与 `coverage=null` 显示 EMPTY。
- 缺口：无独立 `filtered-empty`（与「无候选」共用）；错误分支会把 `candidates` 置空（L289-292），依赖外层短路避免误显示。

### 4.5 转会情报 `TransfersView.vue`（约 1854 行）

- API：`listTransfers / getTransferStats`（经 `useTransfersStore`）、`getSimilarTransfers`、`getClubTransferProfile`、deals 三接口（`Promise.all`，L625-629）、`status` 候选确认/忽略。
- 状态：`taxonomyError / reviewError` 独立；`candidateCount: number | null` 用 null 表示「未返回/未知」，不写成 0（L608-616）。
- 金额：仅 `effective_fee !== null` 计入成交统计（L257-262）；`NumberCell` 对 null 显示 EMPTY；`timelineMaxFee ?? 0` 仅用于条形宽度。
- 首屏：PageHeader → StatHeader → StatStrip 6 项 → 最近成交 rail → Tabs（list / clubs / cost / similar / deals）。
- 缺口：指标在结论前（InsightPanel 在指标之后）；交易类型标签依赖 `TRANSFER_TYPE_LABELS`，`pending` 由 status 表达，`loan-with-option` 无独立类型；无「无交易数据 → 去同步」的引导空状态。

### 4.6 首页 `DashboardView.vue`（约 1073 行）

- API：`getOverview / getDataHubStatus / listImports / listPlayers / getHiddenValue / getSquadOverview / getTransferStats / listTransfers`。`loadAll` 用 `Promise.all` 包 6 个独立 try-catch（L341-411），`hub` 与 `hiddenValue` 在其后**串行**调用且失败静默（L413-429）。
- 状态：仅顶层 `overviewError && !overview` 时 `ErrorState`；其余接口失败被静默，可能出现「KPI 在、区块空」；`hasPlayers` 区分是否导入（L465-479）。
- 首屏：Welcome（存档/俱乐部/连接）→ 5 个 KpiCard → AI 总监简报（最大问题 / 引援机会 / 合同风险 / 关注球员 / 下一步）→ Top 5 身价 → 重要提醒；图表/覆盖度/导入明细在 `<details>` 折叠。
- 结论：已具备「总监工作台」雏形，但 **结论在 5 个 KPI 之后**，且缺「数据完整度 / 最近同步时间 / 系统状态」的统一状态条（任务书 11.1）。

### 4.7 AI 足球总监 `DirectorView.vue` / AI 球探助手 `AgentView.vue`

- Director：`askDirector` + `getDirectorContext`，`requestSeq` 防止旧响应覆盖；报告结构为 conclusion → sections（带 `fact/computed/inference/unavailable` 徽标）→ 风险与缺口 → 下一步 → 来源。
- Agent：会话 CRUD + `sendMessage`；结构化回答更完整（confidence、样本量、可靠性汇总、引用、证据、工具调用折叠）；清空会话有 `ElMessageBox.confirm`。
- 缺口：两者「加关注」直接写入，无二次确认；Director 缺 Agent 的可靠性汇总与证据块；无「任务需用户确认」的显式待办区。

### 4.8 其余页面（诊断/数据/身份/设置）

`DataView`、`GovernanceView`、`IdentityResolutionView`、`PlayerIdentityCenterView`、`SaveIdentityView`、`UnresolvedPlayerView`、`ScoutingView`、`SettingsView`、`CompareView`、`WatchlistView`、`PlayersView`、`PlayerDetailView` 均已使用 `EmptyState/ErrorState/LoadingBlock`（grep 命中 215 次 / 19 个文件），但同样以 `loading + error + 数组长度` 组织，未区分五种状态。本次改造不改变其业务逻辑，只在 P1/P9 统一状态语义与视觉。

## 5. 已知性能与稳定性问题（基线）

| 编号 | 问题 | 证据 | 状态 |
| --- | --- | --- | --- |
| PF-1 | 球员发展榜单 >60s | `development_board` 对每个球员调 `growth_profile`（N+1），真实库 54,570 人 | 待 P10 |
| PF-2 | 数据治理接口偶发超时/取消 | `/api/v1/data-quality/*` 真实库偶发取消 | 待 P10，可能 BLOCKED |
| PF-3 | 表现分析首屏串行 | `getPerformanceMetrics()` 完成后才 `loadBoard()`（PerformanceView L157-164） | 待 P10 |
| PF-4 | 阵容分析首屏 4 连串行 | `loadProfiles → loadUserClub → searchClubOptions → load`（SquadView L487-492） | 待 P10 |
| PF-5 | 首页两次串行 + 静默失败 | hub / hiddenValue 在 Promise.all 之后串行（Dashboard L413-429） | 待 P10 |
| PF-6 | 页面切换旧请求更新状态 | Director 有 `requestSeq`；Development/Performance/Squad 仅用 loading flag | 待 P10 |

## 6. 自动化测试基线

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 类型检查 + 构建 | `cd frontend; npm run build` | PASS（vue-tsc 通过，Vite 构建 18.64s） |
| Playwright E2E | `cd frontend; npx playwright test --workers=1` | **PASS 106/106（2.5m）**，在 `FM27-v4-2` 自身 dev server 上运行 |
| 主题契约 | `tests/e2e/v4.1-theme.spec.ts` | PASS（含 21 路由深色块扫描） |
| 后端 | `cd backend; python -m pytest` | 本阶段未运行（未改后端），P11 统一回归 |

基线运行发现的环境问题（已处理，记录备查）：本机 5173 端口曾残留上一版本 `FM27-v4-1` 的 Vite dev server，Playwright 配置 `reuseExistingServer: true` 会复用它而测到旧代码。本次已终止该进程并确认 `FM27-v4-2` 自行启动 dev server 后重跑，结果为上表 106/106。

## 7. 本次允许修改 / 禁止修改范围

**允许修改：**

- `frontend/src/views/*.vue`、`frontend/src/components/*.vue`、`frontend/src/styles/*`、`frontend/src/utils/*`、`frontend/src/composables/*`（视觉与状态呈现层）。
- 性能问题中**已定位根因的前端请求编排**，以及后端查询层的等价优化（不改变返回结构与语义）。
- 新增测试 `frontend/tests/e2e/*` 与 `docs/v4.2/*`。

**禁止修改（除非证明为 Bug 并独立评估）：**

1. 后端核心 API 契约与响应字段语义。
2. 数据库结构与历史 migration。
3. 存档隔离机制、玩家身份识别与复核。
4. 历史快照追加、canonical 选择、自动修复与审计。
5. Live Reader 只读原则、Desktop Agent 同步机制。
6. AI 业务工具权限边界与用户确认机制。
7. 转会计算与确定性评分逻辑。

**数据真实性红线：** 未知值保持 NULL；不得把缺失显示为 0；不新增虚构球员/交易/比赛/统计；评分必须带依据、样本量与覆盖率；AI 输出区分事实/算法/推断/未知；数据不足必须标注。

## 8. P0 结论

- 基线明确：`8e78b1d`，分支 `feature/v4.2-intelligent-workspace` 已就绪。
- 现有 V4.1 主题令牌与 21 条路由完好，无冲突中的 UI 工作。
- 主要缺口：**五态数据模型缺失**、空状态样式雷同、核心页结论不够前置、球员发展存在 N+1 慢查询。
- 可以进入 P1（全局空状态与数据状态体系）。
