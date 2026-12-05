# V6.0 组件报告

## 1. 新增组件

| 组件 | 路径 | 用途 |
| --- | --- | --- |
| `ClubBadge` | `frontend/src/components/ClubBadge.vue` | 俱乐部徽标占位：名称首字 + 名称哈希稳定色，不伪造官方队徽；无名称显示 `?` |

## 2. 重构组件

| 组件 | 变更 |
| --- | --- |
| `PageHeader` | 统一白色卡片容器；新增 `icon`、`card` 属性与 `leading / meta / actions / tabs` 插槽；标题 22px、说明 13px；页签为蓝色下划线样式；窄屏自动纵排 |
| `KpiCard` | 新增 `icon`、`iconTone`、`delta`、`deltaTone` 属性；图标底色块 + 标签 + 大数值 + 变化量 + 上下文说明；支持整卡路由 |
| `App.vue`（AppShell） | 侧栏选中改为实心 `#1D58A8`；侧栏底部拆分为「同步状态卡 + 当前存档卡」；顶栏改为「全局搜索 + 真实同步状态 + 币种 + 存档 + 通知 + 用户」；移除面包屑，页面标题交由 PageHeader |
| `GlobalSearch` | 触发器改为胶囊搜索框（占位文案 + Ctrl K），窄屏退回图标按钮 |
| `tokens.css` | V6 全量色板与 Element Plus 覆盖 |
| `base.css` | 去除画布径向渐变；页面内边距改由 AppShell 统一；新增四列网格 `sm-grid--4` |
| `DataTable` | 行高与表头底色对齐 V6 表格规范 |

## 3. 复用组件（未改 API，随令牌自动统一）

`SectionCard`、`ChartCard`、`EChart`、`EmptyState`、`ErrorState`、`LoadingBlock`、`InsightPanel`、`TrustBadge`、`AppTag`、`PlayerName`、`CoverageBar`、`TransferFlowCard`、`StatStrip`、`DirectorBrief`、`PlayerDetailDrawer`。

## 4. 统一规则

1. 页面头部一律使用 `PageHeader`（Dashboard 使用其 `leading` 插槽展示俱乐部徽标）。
2. 指标卡一律使用 `KpiCard`：首页 4 张、AI 转会总监 4 张；其余页面保留 `StatStrip` 作为轻量指标条。
3. 空 / 错 / 载入一律使用共享状态组件。
4. 金额一律通过 `formatMoney` / `formatMoneyFor`，未知显示 `—`。
5. 可信度一律通过 `TrustBadge`，颜色之外必须有文字。

## 5. 未新增的组件

任务书列出的 `Sidebar`、`Topbar` 仍由 `App.vue` 内聚实现（避免为拆而拆）；`TransferTermsPanel` 已在转会详情抽屉内以分区形式实现；`AIRecommendationCard` 由首页建议行与 AI 总监推荐卡复用现有卡片结构实现。
