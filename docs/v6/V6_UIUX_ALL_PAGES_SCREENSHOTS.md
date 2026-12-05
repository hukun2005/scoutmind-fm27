# V6.0 全页面截图报告

## 1. 生成方式

- 脚本：`scripts/v6-uiux-screenshots.mjs`
- 方式：Vite dev server（`127.0.0.1:5173`）+ Playwright Chromium + 受控 mock API
- 输出：`docs/v6/screenshots/`
- 说明：mock 用于稳定复现视觉与状态，不代表生产数据；真实数据口径由 Playwright 与后端测试保障。

## 2. 覆盖范围

21 个实际业务路由 × 4 个分辨率 = 84 张：

| 页面 | 路由 | 文件前缀 |
| --- | --- | --- |
| 首页 | `/` | `overview-` |
| 球员探索 | `/players` | `players-` |
| 球员详情 | `/players/12` | `player-detail-` |
| 球员对比 | `/compare` | `compare-` |
| 关注名单 | `/watchlist` | `watchlist-` |
| 阵容分析 | `/squad` | `squad-` |
| 球员发展 | `/development` | `development-` |
| 表现分析 | `/performance` | `performance-` |
| 引援机会 | `/recruitment` | `recruitment-` |
| 角色球探 | `/scouting` | `scouting-` |
| 转会情报 | `/transfers` | `transfers-` |
| AI 转会总监 | `/transfer-director` | `transfer-director-` |
| AI 足球总监 | `/director` | `director-` |
| AI 球探助手 | `/agent` | `agent-` |
| 游戏数据 | `/data` | `data-` |
| 存档管理 | `/save-identity` | `save-identity-` |
| 身份复核 | `/identity` | `identity-` |
| 身份中心 | `/identity-center` | `identity-center-` |
| 待确认球员 | `/unresolved` | `unresolved-` |
| 数据治理 | `/governance` | `governance-` |
| 系统设置 | `/settings` | `settings-` |

分辨率后缀：`-1280x800`、`-1366x768`、`-1440x900`、`-1920x1080`。

## 3. 状态截图

| 文件 | 状态 |
| --- | --- |
| `state-overview-empty-1440x900.png` | 首页空数据：引导同步，不伪造指标 |
| `state-transfers-loading-1440x900.png` | 转会页加载态骨架屏 |
| `state-overview-error-1440x900.png` | 首页接口不可用：错误说明 + 打开数据中心入口 |

## 4. 逐页视觉检查

| 检查项 | 结论 |
| --- | --- |
| 与两张参考图同一视觉体系 | PASS（浅色画布 / 深色侧栏 / 白色卡片） |
| 侧栏统一 | PASS（21 页同一 AppShell） |
| 顶栏统一 | PASS（搜索、同步、币种、存档、通知、用户） |
| 卡片统一 | PASS（PageHeader / SectionCard / KpiCard） |
| 表格统一 | PASS（DataTable 与统一原生表格样式） |
| 图表统一 | PASS（ChartCard + EChart） |
| 信息层级与留白 | PASS（标题 22px、区域标题、辅助文字分层） |
| 旧 UI 遗留 | 未发现深色英雄区；仅侧栏为深色 |
| 拥挤 / 无意义内容 | 已收敛：首页高级信息折叠；AI 总监空提示移除 |

## 5. 未完成清单

1. 真实 FM27 客户端 / 真实存档截图：**BLOCKED（本机无环境）**。
2. 每页「空 / 加载 / 错误」三态截图：仅对首页与转会页生成，其余页面复用共享状态组件，未逐一截图（**PARTIAL**）。
3. 俱乐部官方徽标：无数据源，使用名称首字占位（非伪造）。

## 6. 查看方式

直接打开 `docs/v6/screenshots/` 下对应文件；推荐先看：

- `overview-1440x900.png`（参考图 1 基准）
- `transfer-director-1440x900.png`（参考图 2 基准）
- `overview-1280x800.png`（最小桌面宽度）
- `player-detail-1440x900.png`（浅色球员档案）
