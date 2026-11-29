# V4.3.1 AI 足球总监前端整合报告

日期：2026-11-29

## 一、结论

| 项目 | 状态 |
| --- | --- |
| AI 总监展示当前俱乐部/经理/游戏日期/身份状态 | PASS |
| 最近阵容诊断时间与是否过期 | PASS |
| 当前最重要三个问题 | PASS |
| 俱乐部切换提示 | PASS（逻辑/构建） |
| 全局球员中文姓名统一 | PASS |
| 前端类型检查与生产构建 | PASS |
| Playwright 浏览器回归 | PASS（本地 153 项全部通过） |
| 真实 FM27 截图验收 | NOT_RUN |

## 二、AI 总监工作台新增内容

`frontend/src/views/DirectorView.vue`：

### 2.1 总监简报新增事实

- 当前经理（未识别时显示“未识别（Reader 未提供）”，并标黄）
- 执教俱乐部
- 当前游戏日期（来自 Reader / 存档时钟）
- 身份状态：`已验证 / 待确认 / 已变化 / 不可用 / 证据冲突`
- 最近阵容诊断时间（过期时追加“数据已变化”）
- 当前最重要三个问题（来自最新诊断 `payload.risks`，最多 3 条）

### 2.2 俱乐部切换反馈

- 当身份 `transition=CHANGED` 且最新诊断仍绑定旧区间/旧俱乐部时：
  - 显示“已检测到执教俱乐部变化，正在更新球队分析。”+ 刷新按钮。
- 身份 `CONFLICT`：显示“检测到任职信息变化，但存在冲突证据，请确认后继续。”
- 身份 `UNAVAILABLE`：说明 Reader 未提供可靠经理身份，相关结论标注数据缺失。
- 身份 `PENDING_CONFIRMATION`：说明尚未获得可靠俱乐部身份，请确认后继续。
- 分析未完成时不会显示成功。

### 2.3 数据来源

- `GET /api/v1/squad/career`：`identity` 五状态机。
- `GET /api/v1/squad/diagnostics`：`status` + `latest`。
- 辅助请求失败不影响原有总监问答（`Promise.allSettled`）。

## 三、全局中文姓名

统一入口：

- 组件：`frontend/src/components/PlayerName.vue`（主显中文、副显英文、无中文回退英文）。
- 文本：`frontend/src/utils/format.ts::playerDisplayName()`。

已覆盖页面/组件：

| 场景 | 状态 |
| --- | --- |
| 首页 Dashboard | PASS |
| 球队阵容 Squad | PASS |
| 球员探索 Players | PASS |
| 球员详情 PlayerDetail | PASS |
| 球员对比 Compare | PASS |
| 转会市场 Transfers | PASS |
| 球探报告 Scouting | PASS |
| AI 总监 Director | PASS（本轮补齐） |
| 球员发展 Development | PASS |
| 历史转会 | PASS（球员列） |
| 关注名单 Watchlist | PASS（本轮补齐） |
| 搜索结果 | PASS（与其他列表共用 `PlayerName`） |
| AI 分析报告 | PASS（推荐/球员卡片输出 `name_zh`） |
| 导出文件 | PARTIAL（治理 CSV 为身份复核字段；未新增球员 CSV 导出） |

普通用户界面不展示内存地址、数据库字段、LangGraph 节点、Agent JSON 或 Prompt。

## 四、构建与测试

- `cd frontend; npm run build`：**PASS**（2026-11-29，Vite 构建成功，DirectorView/WatchlistView 正常打包）。
- Playwright：**PASS**（本地 `npm run test:e2e` 153 项全部通过；CI 同名 job 另行验证）。
- 真实 FM27 桌面截图：**NOT_RUN**。

## 五、结论

AI 总监页面已能在首屏说明“谁在执教、在哪支球队、游戏日期、身份是否可信、上次分析何时、当前三大问题”，并在俱乐部切换/身份异常时给出不夸大的提示。前端构建通过；浏览器与真实游戏验收未执行。
