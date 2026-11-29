# V4.2 P11 — 真实数据与 Windows 桌面验收

> 原则：验收用真实存档、真实后端；没有执行的项目写 BLOCKED，不用「理论支持」代替实机结果。

## 1. 验收环境

| 项目 | 值 |
| --- | --- |
| 前端 | `FM27-v4-2/frontend` Vite dev server `127.0.0.1:5173`（`/api` 代理到 8000） |
| 后端 | `FM27-v4-2/backend` uvicorn `127.0.0.1:8000` |
| 数据库 | 真实只读样本 `%TEMP%\sm-v4-05\real.db`，save 2「真实数据样本 FMSuperScout 2026-07-14」 |
| 存档规模 | 54,570 球员 / 148,070 快照 / 游戏内日期 2026-07-14 |
| 浏览器 | Playwright Chromium，1280×720 / 1440×900 / 1920×1080，无接口 mock |
| 截图 | `docs/reports/v4.2/`，8 个核心页 × 3 分辨率 = 24 张 |

## 2. 浏览器验收结果

| 页面 | 1280×720 | 1440×900 | 1920×1080 | 首屏真实内容 |
| --- | --- | --- | --- | --- |
| 首页 | PASS | PASS | PASS | 存档/同步时间、完整度 90%、系统状态、AI 总监简报五项、KPI |
| 球员探索 | PASS | PASS | PASS | 54,570 人可搜索、位置/年龄/能力筛选、密度列表 |
| 阵容分析 | PASS | PASS | PASS | 一线队 17 人、六维 58.2、完整度 38、合同风险 14、诊断顺序 |
| 球员发展 | PASS | PASS | PASS | 数据不足空态：说明「至少 2 个时间点」与下一步，未伪造曲线 |
| 表现分析 | PASS | PASS | PASS | 覆盖口径与样本不足说明，未把缺失记为 0 |
| 引援机会 | PASS | PASS | PASS | 5,334 命中、返回 20、最高 77.4、等级分布 2/11/7、4 条规则不可评估 |
| 转会情报 | PASS | PASS | PASS | 交易明细、类型分布、未知金额显示 — |
| AI 总监 | PASS | PASS | PASS | 存档上下文、执行摘要、可追溯下一步 |

自动化检查（`docs/reports/v4.2/real-data-acceptance.json`）：

- 24/24 页面无横向溢出（`scrollWidth > clientWidth` 均为 false）。
- 24/24 页面无空白页（正文文本长度最低 242 字符，来自发展页空态说明）。
- 24/24 页面无 `/api/v1/*` 4xx/5xx，控制台无 error。
- `problems = 0`。

## 3. 真实数据验收中发现并修复的问题

### 3.1 负数月份被写成「-2 个月后到期」

- 现象：首页「AI 总监简报 · 引援机会」显示 `合同 -2 个月后到期（2026-09-30）`；save 2 的合同日期早于现实系统时间。
- 修复：`recruitment._apply_rule` 按三种情况输出证据——已到期写「已于 N 个月前到期」，当月写「本月到期」，未来写「N 个月后到期」。规则命中条件不变（仍覆盖 12 个月内，已到期合同仍是自由身机会）。
- 验证：真实库 `GET /api/v1/recruitment/hidden-value?limit=3` 返回 `合同已于 3 个月前到期（2026-08-30）`。

### 3.2 「12 个月内到期」与实际口径不符

- 现象：首页 KPI 与阵容结论写「14 名球员 12 个月内到期」，但 `at_risk_count` 实际是「已到期 + 6 个月内」。
- 修复：首页简报、阵容结论、阵容诊断、AI 服务与总监报告统一改为「已到期或 6 个月内到期」，不再放大时间窗。
- 验证：真实库 `at_risk_count=14`，其中 6 个月桶 14 人、已到期 0 人、12 个月桶 0 人。

## 4. 真实库接口计时（uvicorn 8000 + real.db）

| 接口 | 时间 |
| --- | --- |
| `/api/v1/health` | 0.31s |
| `/api/v1/analytics/overview` | 0.21s |
| `/api/v1/squad/overview` | 0.18s |
| `/api/v1/development/board?limit=30&min_age=23` | 2.02s |
| `/api/v1/performance/board?limit=60` | 0.31s |
| `/api/v1/transfers?limit=5` | 0.01s |
| `/api/v1/recruitment/hidden-value?limit=3` | 1.30s（P10 优化前 6.26s） |

## 5. 已知问题（本次不改）

**合同/年龄口径使用现实系统时间，而不是存档游戏日期。**

- 证据：save 2 全部 148,070 条快照的 `game_date` 都是 2026-07-14，而合同分桶与隐性价值使用 `date.today()`（2026-11-28）。
- 影响：合同窗口整体后移约 4.5 个月，会把游戏内尚未到期的合同判为 6 个月内或已到期；首页 14 人合同风险即受此影响。
- 为什么不在 V4.2 改：`squad` 合同分桶、`recruitment` 合同规则、`agents` 文案都依赖同一时间基准，改为「按存档 game_date」属于跨模块口径变更，需要单独评估迁移与测试影响，不能作为验收顺手改动。
- 已做：仅修正明显错误的文案（第 3 节），不改变分桶算法。

## 6. Windows 桌面验收

状态：**BLOCKED_PENDING_USER_INSTRUCTION**

- 原因：桌面壳 `desktop/main/main.js` 在 dev 模式需要 `backend/ScoutMindFM27.exe`（PyInstaller 产物），安装包由 `scripts/build-desktop.ps1` + `scripts/build-installer.ps1` 生成。任务书 2.x 规定「安装包构建按用户明确指令执行」，本轮未获得构建指令，因此未执行。
- 已完成的前置确认：`desktop/package.json`、`desktop/electron-builder.yml`、`desktop/main/main.js` 结构完整；`extraResources` 依赖 `../backend-dist/ScoutMindFM27`、`../frontend/dist`、`../release-assets/live-reader`。
- 待授权后执行的验收清单：
  1. `scripts/build-desktop.ps1`（含 `npm run build` 与 PyInstaller）与 `scripts/build-installer.ps1`，不做代码签名。
  2. 全新安装：确认安装目录可选、桌面与开始菜单快捷方式、首启引导。
  3. 覆盖升级：保留 `%APPDATA%` 数据目录与存档，确认版本号与数据未丢失。
  4. 启动：窗口标题、图标、后端 health、`runtime.json` 端口写入。
  5. 导入真实存档 → 页面切换（首页/球员/阵容/发展/表现/引援/转会/总监）→ AI 查询。
  6. 1280×720 最小窗口下无横向溢出。
  7. 卸载：确认快捷方式移除、`deleteAppDataOnUninstall: false` 行为符合文档、无残留进程。

## 7. 本轮测试

| 检查 | 结果 |
| --- | --- |
| 全量 Playwright（P0–P10 后） | PASS 138/138（2.4m，单 worker） |
| 受影响用例 `v4.2-dashboard` / `v4.2-squad` | PASS 6/6 |
| 后端 agent/director/squad/intelligence 相关 | PASS 74/74 |
| 引援相关后端用例 | PASS 47/47 |
| 真实数据浏览器验收 | PASS 24/24 页面，problems=0 |
| 前端构建 | PASS（9.29s） |
