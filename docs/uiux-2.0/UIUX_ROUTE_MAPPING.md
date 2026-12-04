# UIUX_ROUTE_MAPPING — 旧入口 → 八大中心

单一事实来源：`frontend/src/config/navigation.ts`（导航与页签）+ `frontend/src/router/index.ts`（路由与别名）。

## 1. 八大中心

| 中心 | 序号 | 一级页面（页签） |
| --- | --- | --- |
| 总览 | 01 | 首页 `/` |
| 球员中心 | 02 | 球员探索 `/players`、关注名单 `/watchlist`、球员对比 `/compare`；球员详情 `/players/:id` 归属此中心 |
| 阵容与发展 | 03 | 阵容分析 `/squad`、球员发展 `/development`、表现分析 `/performance` |
| 球探与引援 | 04 | 引援机会 `/recruitment`、角色球探 `/scouting` |
| 转会情报 | 05 | 转会情报 `/transfers` |
| AI 转会总监 | 06 | AI 转会总监 `/transfer-director`、AI 足球总监 `/director`、AI 球探助手 `/agent` |
| 数据中心 | 07 | 游戏数据 `/data`、存档管理 `/save-identity`；高级诊断（折叠）：身份复核 `/identity`、身份中心 `/identity-center`、待确认球员 `/unresolved`、数据治理 `/governance` |
| 设置 | 08 | 系统设置 `/settings` |

## 2. 旧导航 → 新导航

| 旧分组 | 旧入口 | 旧路径 | 新中心 | 新页签 |
| --- | --- | --- | --- | --- |
| 总览 | 首页 | `/` | 总览 | 首页 |
| 球探工作台 | 球员探索 | `/players` | 球员中心 | 球员探索 |
| 球探工作台 | 关注名单 | `/watchlist` | 球员中心 | 关注名单 |
| 球探工作台 | 球员对比 | `/compare` | 球员中心 | 球员对比 |
| 球探工作台 | 阵容分析 | `/squad` | 阵容与发展 | 阵容分析 |
| 球探工作台 | 球员发展 | `/development` | 阵容与发展 | 球员发展 |
| 球探工作台 | 表现分析 | `/performance` | 阵容与发展 | 表现分析 |
| 转会中心 | 引援机会 | `/recruitment` | 球探与引援 | 引援机会 |
| 高级诊断 | 角色球探 | `/scouting` | 球探与引援 | 角色球探 |
| 转会中心 | 转会情报 | `/transfers` | 转会情报 | 转会情报 |
| 转会中心 | AI 转会总监 | `/transfer-director` | AI 转会总监 | AI 转会总监 |
| 智能总监 | AI 足球总监 | `/director` | AI 转会总监 | AI 足球总监 |
| 智能总监 | AI 球探助手 | `/agent` | AI 转会总监 | AI 球探助手 |
| 游戏管理 | 游戏数据 | `/data` | 数据中心 | 游戏数据 |
| 游戏管理 | 存档管理 | `/save-identity` | 数据中心 | 存档管理 |
| 高级诊断 | 身份复核 | `/identity` | 数据中心 | 高级诊断 › 身份复核 |
| 高级诊断 | 身份中心 | `/identity-center` | 数据中心 | 高级诊断 › 身份中心 |
| 高级诊断 | 待确认球员 | `/unresolved` | 数据中心 | 高级诊断 › 待确认球员 |
| 高级诊断 | 数据治理 | `/governance` | 数据中心 | 高级诊断 › 数据治理 |
| 顶栏/用户菜单 | 系统设置 | `/settings` | 设置 | 系统设置 |

## 3. 历史别名（重定向，零死链）

| 旧/常见链接 | 重定向到 |
| --- | --- |
| `/overview` | `/` |
| `/player-center`、`/player` | `/players` |
| `/shortlist` | `/watchlist` |
| `/squad-analysis`、`/squad-development` | `/squad` |
| `/player-development` | `/development` |
| `/performance-analysis` | `/performance` |
| `/scout` | `/recruitment` |
| `/scout-role` | `/scouting` |
| `/transfer-intel`、`/transfer-intelligence` | `/transfers` |
| `/ai-director` | `/transfer-director` |
| `/ai-scout` | `/agent` |
| `/data-center` | `/data` |
| `/saves` | `/save-identity` |
| `/system` | `/settings` |
| 其他未知路径 | `/`（保持原有兜底行为） |

## 4. 页面状态保留

- 球员详情 `/players/:id`：顶栏面包屑显示「球员中心 / 球员详情」，页签高亮「球员探索」，返回链接回到 `/players`。
- 引援机会的查询参数（`?slot=`）与转会总监的 `?instance_id=&tab=` 原样保留，重定向不吞查询串。
- 存档选择、币种选择、导航收起状态分别保存在 Pinia 与 localStorage（`scoutmind.navCollapsed`），切换中心不重置。
