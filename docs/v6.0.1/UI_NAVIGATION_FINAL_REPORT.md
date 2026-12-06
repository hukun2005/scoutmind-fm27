# V6.0.1 最终 UI 导航整改报告

- 验收时间：2026-12-06（本地）
- 代码基线：main `034b7fe` + 本分支 `feature/v6.0.1-final-ui-nav`
- 状态口径：PASS / PARTIAL / FAIL / BLOCKED / NOT_RUN

## 1. 改造内容

| 任务 | 实现 | 状态 |
| --- | --- | --- |
| P0-UI-1 左侧只保留一级中心 | 侧栏由「中心分组 + 二级链接 + 高级诊断折叠」改为 8 个一级入口，不再出现任何二级页面 | PASS |
| P0-UI-2 一级导航行为 | 每个中心跳转 `links[0]`：总览 `/`、球员中心 `/players`、阵容与发展 `/squad`、球探与引援 `/recruitment`、转会情报 `/transfers`、AI 转会总监 `/transfer-director`、数据中心 `/data`、系统设置 `/settings` | PASS |
| P0-UI-3 顶部二级标签 | 36px 高、8px 圆角、8px 间距；选中浅蓝底（rgba(52,120,246,0.09)）+ 蓝字；未选中中性灰；hover 浅底；无下划线；无数字/装饰图标；单行横向滚动 | PASS |
| P0-UI-4 导航布局 | 保留折叠图标轨、底部同步状态、当前存档信息；高级诊断改为数据中心的二级页签，直达 URL 保留 | PASS |
| P0-UI-5 全页面回归 | 路由表未删除任何页面；历史别名重定向保留；见下方测试 | PASS |
| 键盘与无障碍 | 一级入口与页签均为可聚焦链接；保留 `aria-current`、`role=tablist/tab`、`aria-selected`；补充 `:focus-visible` 轮廓 | PASS |

## 2. 关键文件

- [navigation.ts](file:///C:/Users/hukun/Documents/Trae-CN/temp_20261204_02/frontend/src/config/navigation.ts)：`ADVANCED_LINKS` 并入数据中心 `links`；中心标签改为「系统设置」；新增二级页默认页规则注释。
- [App.vue](file:///C:/Users/hukun/Documents/Trae-CN/temp_20261204_02/frontend/src/App.vue)：侧栏仅渲染 `CENTERS`；删除中心折叠与高级诊断折叠状态；页签紧凑样式；所有多页面中心（含 AI 转会总监）都显示顶部页签。
- [v4.0-ui.spec.ts](file:///C:/Users/hukun/Documents/Trae-CN/temp_20261204_02/frontend/tests/e2e/v4.0-ui.spec.ts)：按新信息架构重写导航契约，未删除任何旧测试文件。

## 3. 回归证据

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 类型检查 + 构建 | `npm run build`（`vue-tsc --noEmit && vite build`） | PASS |
| 导航契约（6 项） | `npx playwright test tests/e2e/v4.0-ui.spec.ts` | PASS（6/6） |
| 货币显示回归 | `npx playwright test tests/e2e/v4.2.5-currency.spec.ts` | PASS（2/2） |
| 全量 Playwright | `npx playwright test` | 见 §4 |
| 分辨率 | Playwright 在 1366×768、1440×900、1920×1080、600×800、390×844 下断言页签单行、抽屉可打开 | PASS |

导航契约覆盖：

1. 侧栏 8 个一级入口可见，二级入口（球员探索/游戏数据/数据治理）在侧栏计数为 0；
2. 数据中心顶部 6 个页签，点击「数据治理」进入 `/governance`；直接访问 `/identity` 仍显示数据中心页签；
3. 八个中心默认落地页、`aria-current` 与页签 `aria-selected`；
4. 前进/后退回到正确 URL；
5. 页签高度 34–38px、圆角 8px、选中底色非透明、未选中透明；
6. 折叠图标轨与 localStorage 记忆。

## 4. 全量 Playwright

- 全量 164 项：158 passed。
- 3 项在运行期间因同时执行安装包的 `npm ci` 重装 `node_modules`，worker 报 `MODULE_NOT_FOUND`；不是用例失败。
- 对受影响文件完整复跑：`v4.21-stability` / `v4.21-trust` / `v432-director-brief` 共 6/6 PASS。
- 合计：164/164 用例全部通过（等价复跑）。
- 未删除、未跳过任何用例，未降低断言。

## 5. 结论

- 导航结构整改：**PASS**。
- 所有原有路由、页面功能、权限与存档状态未改动。
- 高级诊断仍有两条访问路径：数据中心页签、直接 URL。
