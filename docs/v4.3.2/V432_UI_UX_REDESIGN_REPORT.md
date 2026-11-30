# V4.3.2 UI/UX 重设计报告

## 1. 结论

V4.3.1 已建立 Premium Light 设计令牌、`PageHeader / PlayerName / GlobalSearch / EChart / currency` 等公共组件。本轮不推翻既有体系，重点补齐「AI 足球总监九段式工作台」与任务状态语义，并保持全部既有页面结构与 E2E 选择器稳定。

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| Premium Light 令牌 | PASS（已有） | 品牌蓝 `#315FCE`、浅色画布、白色表面 |
| 九段式总监工作台 | PASS（本轮） | 新增 `DirectorBrief.vue` |
| 任务上下文失效状态 | PASS（本轮） | `stale_context` → 「上下文已变化」warning |
| 首页入口 | PASS（本轮） | 总监简报 footer 增加「查看九段式结论 →」 |
| 响应式 | PASS（既有 + 本轮） | 九段卡片 `auto-fit`，窄屏单列 |
| 全页面视觉重做 | NOT_RUN | 本轮不做大范围翻新，避免破坏已验收信息架构 |

## 2. 九段式工作台

新增 `frontend/src/components/DirectorBrief.vue`：

- 头部：九段标题 + 上下文行（俱乐部 / 赛季 / 游戏日期 / 诊断状态）+ 总体置信度徽标。
- 九段卡片：编号、标题、分段置信度；每条结论显示标签与说明；证据折叠在 `<details>` 中，默认不干扰阅读。
- 缺失信息：每段 `gaps` 独立列出，未知不隐藏。
- 页脚：全局 warnings、算法版本、生成时间。
- 加载/错误/空态：分别使用 `LoadingBlock`、`ErrorState`、明确空文案。
- `compact` 模式：只展示情况/问题/行动/需求四段，供首页复用（本轮先保留接口，未在首页展开）。

`DirectorView.vue` 在上下文横幅下方接入该组件；简报加载失败不影响总监问答与原有简报。

## 3. 状态与语义

- `AgentTaskStatus` 增加 `stale_context`；`AgentTaskPanel` 显示「上下文已变化」并使用 warning 色。
- 历史任务保留在任务列表与历史报告中，但不会被当作当前俱乐部结论（后端配合）。

## 4. 信息架构

- 首页「AI 总监简报」保持第一屏顺序：状态条 → 总监简报 → KPI；新增「查看九段式结论」入口，不新增重复 KPI。
- 总监页：九段式简报 → 原有问答工作台（上下文 / 对话 / 球员卡片）；信息层级从「结论」到「操作」递进。
- 未新增空白图表或装饰性模块；所有新区域都有真实数据或明确缺失说明。

## 5. 响应式与主题

- 九段网格 `grid-template-columns: repeat(auto-fit, minmax(280px, 1fr))`；≤720px 单列。
- 全部颜色/间距/圆角使用既有 `--sm-*` 令牌，未引入深色块或硬编码品牌色。

## 6. 验证

| 检查 | 结果 |
| --- | --- |
| `npm run build` | PASS（8.88s） |
| `npx vue-tsc --noEmit` | PASS（无输出） |
| Playwright：`v432-director-brief` | PASS（九段全部渲染、gaps 可见、证据折叠） |
| Playwright：`v4.2-ai / v4.21-ai / v4.2-dashboard / v4.2-states` | 16 PASS |
| Playwright：`v4.2-density / v4.1-theme` | 6 PASS（Premium Light、全路由无深色块） |

## 7. 未完成 / 限制

- 1920/1600/1366 三档人工视觉走查：NOT_RUN（无真实浏览器截图环境下的逐像素评审）。
- 首页 compact 九段：接口已就绪，未默认展开，避免首页重复信息。
- 联赛/俱乐部页面视觉统一：沿用既有组件，未做专项重排。
- 真实数据下的长文本/超长姓名截断：使用既有 `PlayerName` 与 CSS，未做专项大数据验证。
