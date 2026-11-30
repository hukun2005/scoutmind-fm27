# V4.3.3 UI/UX 收口报告

日期：2026-11-30  
状态：**关键页面与状态 = PASS（自动化 + 构建）**；**多分辨率真实视觉走查 = PARTIAL（仅 1366/1440/1600/1920 横向溢出自动化）**。

## 1. 页面范围

| 页面 | 路由/组件 | 本轮核对 |
| --- | --- | --- |
| 球员探索 | `PlayersView.vue` | 中文优先、筛选即时生效、翻页/排序保留、空/错/加载 |
| 球员详情 | `PlayerDetailView.vue` | 英文原名只在详情出现（`show-original`） |
| 详情抽屉 | `PlayerDetailDrawer.vue` | 同上 |
| 对比 | `CompareView.vue` | 详情面板显示英文原名 |
| 阵容 | `SquadView.vue` | 评分失败保留错误上下文 |
| 转会 | `TransfersView.vue` | pending 与 completed 分开，未知金额显示 — |
| AI 总监 | `DirectorView.vue` | 九段式、缺失信息、可信度 |
| 数据质量 | 质量/治理视图 | 8 状态、修复预览/历史 |

## 2. 中文优先（本轮变更）

- [`PlayerName.vue`](file:///C:/Users/hukun/Desktop/FM27/frontend/src/components/PlayerName.vue)：新增 `showOriginal`，默认 **false**；默认只显示中文，英文原名不再作为副标题常驻。
- [`utils/format.ts:playerDisplayName`](file:///C:/Users/hukun/Desktop/FM27/frontend/src/utils/format.ts#L77-L94)：默认返回中文；仅 `showOriginal: true` 时返回 `中文 · English`。
- 详情页/抽屉/对比详情显式开启 `show-original`，满足“只在身份核对区域显示英文”。
- 无中文名时回退英文，不编造翻译。
- 新增 Playwright：`中文姓名：表格默认只显示中文，详情抽屉才显示英文原名`（使用真实 `name_zh` 字段契约，不依赖本地词典）。

## 3. 筛选体验（本轮变更）

- 年龄、CA、PA、身价、周薪改为 `input` 即时写入 + 既有 200ms 防抖，不再依赖失焦；
- 新增回归：返回上一页保留 CA、多条件翻页保留、快速连续修改只提交最终值；
- 筛选 chip、清空单项、清空全部保持原行为。

## 4. 状态设计核对

| 状态 | 行为 |
| --- | --- |
| 空 | 显示真实空状态与可执行下一步，不显示假数据 |
| 加载 | 骨架/加载态，不闪烁旧数据 |
| 失败 | 保留错误上下文与重试，不显示为空 |
| 部分数据 | 显示“缺失字段 + 原因”，不补 0 |
| 过期 | `stale_context` 明确提示，旧结果不冒充当前 |
| 无本队 | 明确“请指定本队”，不按声望猜测 |

## 5. 视觉与响应式

- Premium Light tokens（背景、卡片、边框、阴影、语义色）统一；
- Playwright 覆盖 1366×768、1440×900、1600×900、1920×1080 无横向溢出（`v3.3.1.spec.ts`、`v4.0-03`）；
- 主题测试 `v4.1-theme.spec.ts` 全部路由切换无深色背景块（CI 通过）。

## 6. 可访问性

- 关键操作有 `aria-label`（筛选、翻页、关注、对比、抽屉关闭）；
- 键盘：Ctrl+K 全局搜索、Tab 顺序、Esc 关闭抽屉；
- 表格列头为按钮，支持键盘排序。

## 7. 未完成

- 未做人工多设备截图走查（无真实浏览器截图产出）；
- 手机宽度（< 1024）不在当前产品范围，未验收。
