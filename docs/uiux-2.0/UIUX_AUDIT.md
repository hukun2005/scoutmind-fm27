# UIUX_AUDIT — ScoutMind FM27 全应用 UI/UX 审计（UIUX 2.0）

- 审计基线：`main` @ `4fc01bd`（Merge PR #64）
- 审计方式：读取 `frontend/src/router/index.ts`、`views/`、`components/`、`api/`、`styles/`、`tests/e2e/`，并核对后端路由前缀 `/api/v1`
- 工作分支：`feature/uiux-2.0-refactor`

## 1. 技术栈（以实际代码为准）

| 项 | 实际 |
| --- | --- |
| 框架 | Vue 3.5 + `<script setup>` + TypeScript 5.7 |
| 构建 | Vite 6（dev server 预热、`/api` 代理到 `127.0.0.1:8000`） |
| 路由 | vue-router 4（HTML5 history，`src/router/index.ts` 单文件路由表） |
| 状态 | Pinia（`session` / `players` / `compare` / `transfers` / `onboarding`） |
| UI 库 | Element Plus 2.9（zh-CN，全局浅色变量覆盖） |
| 图表 | ECharts 5.6，统一封装为 `components/EChart.vue` + `utils/chart.ts` |
| 样式 | CSS 变量设计令牌（`styles/tokens.css`）+ 基础层 `base.css` + Element 覆盖 `element.css` |
| 测试 | Playwright E2E（31 个 spec，多数自带 API mock），无单测框架 |

## 2. 改版前路由与页面清单（21 条）

| # | 路径 | 视图 | 改版前导航分组 | 数据来源 |
| --- | --- | --- | --- | --- |
| 1 | `/` | DashboardView | 总览 | analytics/overview、squad/overview、players、transfers、data-hub/status |
| 2 | `/players` | PlayersView | 球探工作台 | players |
| 3 | `/players/:id` | PlayerDetailView | （详情） | players/:id、development、valuation、watchlist |
| 4 | `/compare` | CompareView | 球探工作台 | players/compare |
| 5 | `/watchlist` | WatchlistView | 球探工作台 | watchlist |
| 6 | `/squad` | SquadView | 球探工作台 | squad/overview |
| 7 | `/development` | DevelopmentView | 球探工作台 | development |
| 8 | `/performance` | PerformanceView | 球探工作台 | performance |
| 9 | `/scouting` | ScoutingView | 高级诊断 | scouting |
| 10 | `/recruitment` | RecruitmentView | 转会中心 | recruitment/* |
| 11 | `/transfers` | TransfersView | 转会中心 | transfers/*、deals |
| 12 | `/transfer-director` | TransferDirectorView | 转会中心 | transfer-director、transfer-learning |
| 13 | `/director` | DirectorView | 智能总监 | director |
| 14 | `/agent` | AgentView | 智能总监 | agent、agentTasks |
| 15 | `/data` | DataView | 游戏管理 | datahub、imports、captures、status |
| 16 | `/save-identity` | SaveIdentityView | 游戏管理 | saveIdentity、saves |
| 17 | `/identity` | IdentityResolutionView | 高级诊断 | identity |
| 18 | `/identity-center` | PlayerIdentityCenterView | 高级诊断 | identityCenter |
| 19 | `/unresolved` | UnresolvedPlayerView | 高级诊断 | unresolved |
| 20 | `/governance` | GovernanceView | 高级诊断 | governance |
| 21 | `/settings` | SettingsView | 顶栏/用户菜单 | system、currency、preferences |

## 3. 发现的主要问题

1. **信息架构与任务脱节**：球员相关 6 个入口与「转会中心」并列，阵容/发展/表现被塞进「球探工作台」，普通用户难以判断该去哪。
2. **重复入口**：`/director`、`/agent`、`/transfer-director` 分散在两个分组，实际是同一 AI 决策能力的三层视图。
3. **视觉不统一**：设计令牌为 V4.1 品牌蓝 `#315FCE` + 全浅色，与目标效果图（深色主导航 + 白色内容区）不一致；首页英雄区缺乏视觉锚点。
4. **导航层级缺失**：只有侧栏一级分组，没有中心内的页签；顶栏标题与面包屑信息重复且无中心归属。
5. **技术页面暴露**：身份/治理页面虽已折叠，但仍以「高级诊断」独立分组出现，与「数据中心」关系不清。
6. **卡片噪音**：KPI 数值右对齐、区块顶部渐变光线无处不在，信息密度与可扫读性受损。
7. **旧链接风险**：无历史别名重定向，任何入口改名都会产生死链。

## 4. 不允许删除的业务能力（改版约束）

- 球员唯一标识：`instance_id`；姓名只用于显示，中文名优先、英文原名兜底。
- 存档隔离：所有请求带 `save_id`；切换存档必须重新拉取。
- 货币：默认跟随 FM27 游戏内货币，支持独立显示币种，原始金额与币种不覆盖。
- 转会口径：已完成 / 未完成 / 传闻分离；条款上限不得当作已支付金额；未知金额显示 `—` 而非 `0`。
- AI：只使用真实交易样本，样本不足必须显式说明，不得伪造案例。
- 数据导入、同步、身份校验、数据质量与高级诊断能力全部保留。

## 5. 现有 E2E 契约（必须继续通过）

| Spec | 契约要点 |
| --- | --- |
| `v4.0-ui.spec.ts` | 侧栏含 球员探索/引援机会/游戏数据；不含「球员中心」链接；高级诊断默认折叠；首页 `.brief` 五个问题 + `.stat-strip` 顺序；侧栏可收起并持久化 |
| `v4.2-dashboard.spec.ts` | 状态条 → 总监简报 → KPI 顺序；简报 5 个按钮；折叠区唯一 |
| `v4.2-density.spec.ts` | 存档与同步时间只在状态条出现一次 |
| `v4.1-theme.spec.ts` | 设计令牌与应用外壳配色（本次按新设计契约更新，见 MIGRATION_REPORT） |
| 其余 27 个 spec | 各业务页面的结论层、空/错/加载状态与关键交互 |

## 6. 结论

改版策略：**保留全部路由与业务逻辑，重写外壳与导航，统一设计令牌，逐页收敛视觉**。
旧路径全部保留为正式入口，新增常用别名重定向，确保零死链。
