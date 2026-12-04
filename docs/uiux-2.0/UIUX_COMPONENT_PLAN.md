# UIUX_COMPONENT_PLAN — 通用组件清单

原则：**优先复用既有组件，只在确有多处复用价值时新增**；不为数量抽象。

## 1. 复用（本轮统一改造）

| 组件 | 路径 | 本轮改动 |
| --- | --- | --- |
| AppShell | `src/App.vue` | 重写：深色侧栏 + 八大中心 + 中心页签 + 新顶栏与面包屑 |
| Sidebar（内嵌于 AppShell） | `src/App.vue` | 中心分组、序号、激活态左侧色条、图标轨、抽屉、高级诊断折叠 |
| Topbar（内嵌于 AppShell） | `src/App.vue` | 面包屑（中心/页面）、搜索、同步 chip、币种、存档、通知、用户菜单 |
| PageHeader | `components/PageHeader.vue` | 保持 API，沿用标题 + 一句话说明 + meta + actions 结构 |
| SectionCard | `components/SectionCard.vue` | 去掉无处不在的顶部渐变光线，仅 `accent` 保留；标题 17px |
| KpiCard | `components/KpiCard.vue` | 数值与说明改为左对齐、等宽数字、强调色改为品牌蓝实色 |
| StatStrip | `components/StatStrip.vue` | 令牌化颜色，保持数据顺序契约 |
| DataTable | `components/DataTable.vue` | 令牌化；保持固定表头、排序、键盘行激活 |
| EmptyState / ErrorState / LoadingBlock | `components/` | 令牌化，统一空/错/加载语义 |
| PlayerName | `components/PlayerName.vue` | 中文名优先 + 英文原名辅助的展示保持不变 |
| PlayerDetailDrawer / GlobalSearch / AppTag / ScoreBadge / CoverageBar | `components/` | 颜色统一到新令牌 |
| EChart + chart.ts | `components/EChart.vue`、`utils/chart.ts` | 图表色板切换为 `#3478F6 / #16A36A / #E9A23B / #D94B4B`，坐标轴文字换新灰阶 |

## 2. 新增

| 文件 | 作用 | 复用点 |
| --- | --- | --- |
| `src/config/navigation.ts` | 八大中心、页签、高级诊断、路由归属推导 | AppShell（侧栏/页签/面包屑）、router meta、测试 |
| `.center-tabs` / `.center-tab`（AppShell 内） | 中心内一级页面页签 | 所有多页签中心（球员、阵容、球探、AI、数据中心） |
| `.nav-center`（AppShell 内） | 侧栏中心分组标题（序号 + 名称，非链接） | 8 个中心 |

## 3. 未新增（有意）

`StatCard`、`PlayerCard`、`PlayerTable`、`ClubBadge`、`PositionBadge`、`CurrencyValue`、`ChartPanel`、`FilterBar`、`SearchPanel`、`DetailDrawer`、`ConfirmDialog`、`NotificationCenter`、`DataCoverageIndicator`、`EvidenceIndicator`、`TransferTermsPanel`、`AIRecommendationCard`：
现有 `KpiCard / DataTable / AppTag / ScoreBadge / ChartCard / FilterPanel / PlayerDetailDrawer / CoverageBar / InsightPanel / TrustBadge / ConfidenceTag` 已覆盖同等职责。
新增同义组件会产生两套实现，违背「组件必须真正复用」的要求，因此本轮不新增空壳组件。

## 4. 无障碍与键盘

- 跳转主内容链接、`aria-current="page"`、`aria-selected`（页签）、`aria-expanded`（折叠）。
- 侧栏条目均有 `title` 与文字标签；图标轨模式隐藏文字时仍有 `title`。
- 中心分组标题是原生 `button`：默认展开，点击折叠/展开，`aria-expanded` + `aria-controls` 同步；Enter / Space 可操作，`:focus-visible` 有可见焦点环；折叠状态下若进入该中心页面会自动展开。
- 表格行支持 Enter/Space 激活；弹层支持 Esc 关闭。
- 状态不只用颜色：成功/警告/错误均有文案或图标。
