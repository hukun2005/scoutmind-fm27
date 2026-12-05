# V6.0 全应用统一视觉重构 — 执行前审计

- 审计时间：2026-12-05
- 仓库：`hukun2005/scoutmind-fm27`
- 基线：`main` = `d9dee153dd318b8db27b78a32f9119a061698cc1`（PR #66 已合并，UIUX 2.0 + 2.1）
- 工作分支：`feature/v6-uiux`（从与 main 完全一致的树 `dfd53acd6e395a32af8dd2068525d7bc7ade5ab2` 创建）
- 开放 PR：无（`gh pr list --state open` 返回空）
- PR #66 CI：全部通过（Frontend / Backend / Playwright / PostgreSQL / .NET / Quality Gate）

## 1. 页面清单（全部实际业务路由）

| 中心 | 页面 | 路由 | 视图文件 | 现状 |
| --- | --- | --- | --- | --- |
| 总览 | 首页 | `/` | `DashboardView.vue` | 深色英雄区 + 状态条 + 简报 + KPI，与效果图 1 结构不同 |
| 球员中心 | 球员探索 | `/players` | `PlayersView.vue` | 工具栏 + 表格，缺少球员卡片与统一筛选栏 |
| 球员中心 | 球员详情 | `/players/:id` | `PlayerDetailView.vue` | 信息完整，头部缺少统一 Hero 卡 |
| 球员中心 | 球员对比 | `/compare` | `CompareView.vue` | 功能完整，视觉依赖旧卡片 |
| 球员中心 | 关注名单 | `/watchlist` | `WatchlistView.vue` | 功能完整 |
| 阵容与发展 | 阵容分析 | `/squad` | `SquadView.vue` | 信息密集，缺少球场/深度可视化层级 |
| 阵容与发展 | 球员发展 | `/development` | `DevelopmentView.vue` | KPI + 图表，可统一 |
| 阵容与发展 | 表现分析 | `/performance` | `PerformanceView.vue` | KPI + 图表，可统一 |
| 球探与引援 | 引援机会 | `/recruitment` | `RecruitmentView.vue` | 列表 + 详情，可统一 |
| 球探与引援 | 角色球探 | `/scouting` | `ScoutingView.vue` | 单卡片，信息层级弱 |
| 转会情报 | 转会情报 | `/transfers` | `TransfersView.vue` | 2.1 已完成工作台与条款抽屉，需视觉升级 |
| AI 转会总监 | AI 转会总监 | `/transfer-director` | `TransferDirectorView.vue` | 2.1 已有三段式，但头部/KPI 与效果图 2 不同 |
| AI 转会总监 | AI 足球总监 | `/director` | `DirectorView.vue` | 对话式，可统一头部 |
| AI 转会总监 | AI 球探助手 | `/agent` | `AgentView.vue` | 对话式，可统一头部 |
| 数据中心 | 游戏数据 | `/data` | `DataView.vue` | 技术信息偏多 |
| 数据中心 | 存档管理 | `/save-identity` | `SaveIdentityView.vue` | 功能完整 |
| 高级诊断 | 身份复核 | `/identity` | `IdentityResolutionView.vue` | 默认折叠入口 |
| 高级诊断 | 身份中心 | `/identity-center` | `PlayerIdentityCenterView.vue` | 默认折叠入口 |
| 高级诊断 | 待确认球员 | `/unresolved` | `UnresolvedPlayerView.vue` | 默认折叠入口 |
| 高级诊断 | 数据治理 | `/governance` | `GovernanceView.vue` | 默认折叠入口 |
| 设置 | 系统设置 | `/settings` | `SettingsView.vue` | 分组设置，可统一 |

历史别名（16 条）全部重定向，保持不变。

## 2. 当前设计问题

1. 首页英雄区为深色渐变，与效果图 1 的「浅色俱乐部 Hero + 页签」不一致。
2. 首页信息顺序为「状态条 → 简报 → KPI」，与效果图「Hero → KPI → 建议/雷达/动态 → 趋势/合同风险」不一致。
3. KPI 卡片没有图标与变化量，视觉权重低于效果图。
4. 侧栏选中项是半透明蓝色块 + 左侧细条，效果图为整块实心 `#1D58A8`。
5. 顶栏左侧是面包屑，效果图为全局搜索；同步状态只显示时间，没有「数据已同步」语义。
6. 页面头部（`PageHeader`）为白底无容器，各页头部与内容缺少统一卡片化层级。
7. AI 转会总监头部无图标、副标题与主操作按钮组，KPI 区域缺失。
8. 各页表格/卡片虽有共享组件，但间距、标题字号与状态标签存在细微差异。
9. 页面背景为 `#F5F7FA`，效果图为更冷的 `#F2F6FC`。

## 3. 需要重构的组件

- `styles/tokens.css`：V6 色板（背景、导航、选中、文本、边框）。
- `styles/base.css`：页面留白、网格、表格与卡片节奏。
- `App.vue`：侧栏选中态、顶栏搜索与真实同步状态、页签样式。
- `PageHeader.vue`：统一 Hero 容器，支持图标、徽标、页签、操作区。
- `KpiCard.vue`：图标、数值、变化量、上下文说明。
- `SectionCard.vue`：标题层级与内边距。
- `TransferFlowCard.vue`：作为首页「转会市场动态」的图表来源。
- 新增 `ClubBadge.vue`：俱乐部徽标占位（无真实徽标时使用首字母，不伪造图片）。

## 4. 必须保留的业务能力

- FM27 后台被动读取、多存档隔离、球员唯一 ID。
- 游戏内简体中文姓名优先，缺失时显示英文原名，不自行翻译。
- 游戏日期、时区、货币自动读取；切换显示币种不影响原始金额。
- 历史交易保留原始金额与币种，历史汇率按交易日期。
- 转会类型/条款完整记录；未完成交易与成交分离；未知金额显示 `—`。
- AI 自动学习、数据去重与验证、演示数据标记。
- 所有现有 API、数据库字段、路由与高级诊断入口。

## 5. 测试与冲突评估

- 现有 Playwright 32 个 spec，162 条用例，基线 161 通过 + 1 条既有 flake 单跑通过。
- 受视觉令牌影响的既有断言：
  - `v4.1-theme.spec.ts`：色值断言需更新为 V6。
  - `v4.2-dashboard.spec.ts`：首屏顺序断言需更新为 V6 信息架构。
- 无开放 PR，无文件冲突；所有改动在 `feature/v6-uiux` 分支完成，不直接推送 main、不合并 PR。
- 环境限制：本机 git 代理不可用，无法 fetch；已通过 GitHub API 校验本地 HEAD 树与 main 树一致（`dfd53acd...`），确保基于最新代码。

## 6. 重构计划

1. Phase 1：V6 令牌与基础样式。
2. Phase 2：AppShell（侧栏、顶栏、页签、页面容器）。
3. Phase 3：首页与 AI 转会总监按效果图重构。
4. Phase 4–5：球员中心、球员详情、阵容与发展。
5. Phase 6–7：球探与引援、转会情报。
6. Phase 8：数据中心与设置。
7. Phase 9–10：响应式、测试、四分辨率截图、11 份交付文档。
