# UIUX_TEST_REPORT — 测试与构建结果

执行环境：Windows / PowerShell 7 / Node 22 / Chromium（Playwright 自带）
执行时间：2026-12-04
分支：`feature/uiux-2.0-refactor`

## 1. 类型检查

```
cd frontend
npx vue-tsc --noEmit
```

结果：**通过**（0 错误）。`npm run build` 已内置该步骤。

## 2. 生产构建

```
cd frontend
npm run build
```

结果：**通过**，`✓ built in 8.57s`。主要 chunk：

| 产物 | 体积 | gzip |
| --- | --- | --- |
| `index-*.js` | 1,211.71 kB | 404.49 kB |
| `EChart-*.js` | 523.86 kB | 175.48 kB |
| `TransferDirectorView-*.js` | 66.52 kB | 18.29 kB |
| `DataView-*.js` | 52.18 kB | 17.38 kB |
| `TransfersView-*.js` | 49.05 kB | 15.96 kB |
| `PlayersView-*.js` | 44.04 kB | 13.67 kB |
| `PlayerDetailView-*.js` | 42.59 kB | 14.32 kB |

路由级代码分割保持原状，未引入新的首屏依赖。

## 3. E2E（Playwright，全量）

```
cd frontend
npx playwright test
```

结果：**159 passed（3.4m）**，0 failed，0 skipped。

覆盖范围：

- 导航与外壳：`v4.0-ui`（分组、中心分组点击折叠与键盘 Enter/Space、折叠后自动展开当前中心、图标轨持久化）、`v4.1-theme`（新设计令牌、深色导航、浮层浅色、全路由深色块扫描）
- 首页：`v4.2-dashboard`（状态条 → 简报 → KPI 顺序、5 个结论入口、无空壳模块）、`v4.2-density`（无重复信息）
- 球员：`v4.0-03-players`（搜索/高级筛选/排序/分页/关注/对比/详情抽屉/空·载入·错误态/1366·1600·1920 无横向溢出）
- 阵容与发展：`v4.2-squad`、`v4.2-development`、`v4.2-performance`
- 引援与转会：`v4.2-recruitment`、`v4.2-transfers`、`v4.2-states`
- AI：`v4.2-ai`、`v4.21-ai`、`v432-director-brief`
- 数据与治理：`unresolved`、`v4.21-trust`、`v3.3.x`
- 货币：`v4.2.5-currency`（换算、未知与零值不篡改、刷新后保留）
- 稳定性：`v4.21-stability`（取消旧请求、过期响应不覆盖）

> 说明：`v4.1-theme.spec.ts` 的断言已按 UIUX 2.0 设计契约更新（见 `UIUX_MIGRATION_REPORT.md` 第 3 节），测试文件未被删除或跳过。

## 4. 视觉验收截图

```
node scripts/uiux-2.0-screenshots.mjs   # 需先启动 npm run dev (127.0.0.1:5173)
```

9 张 1440×900 截图见 `docs/uiux-2.0/screenshots/`，详见 `UIUX_SCREENSHOT_REPORT.md`。

## 5. GitHub Actions（PR #66）

| 检查 | 结果 |
| --- | --- |
| Frontend (typecheck + build) | ✅ pass（58s） |
| Playwright (governance) | ✅ pass（3m58s） |
| Upload / identity / agent isolation regressions | ✅ pass（3m35s） |
| PostgreSQL migration compatibility | ✅ pass（52s） |
| .NET readers and agent | ✅ pass（1m13s） |
| Backend (pytest + migrations) | ⏳ 撰写时仍在运行（同一时段 `main` 的同一任务也在长时间运行，属仓库既有耗时，本次未改动后端） |

## 6. 未执行项与原因

| 项 | 状态 | 原因 |
| --- | --- | --- |
| 后端回归测试（pytest） | 未执行 | 本机未安装后端依赖与数据库；本次未改动任何后端文件 |
| 真实存档数据联调 | 阻塞 | 本机无 FM27 游戏客户端与存档，无法产生真实 API 数据；页面数据链路与接口未改动 |
| ESLint | 未执行 | 仓库未配置 ESLint 脚本与配置文件，`npm run` 无对应命令 |
| 截图中的真实业务数值 | 演示数据 | 截图使用 Playwright 注入的固定报文，仅用于视觉验收 |
