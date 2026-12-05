# V6.0 测试报告

## 1. 前端静态检查

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| TypeScript | `npx vue-tsc --noEmit` | PASS |
| 生产构建 | `npm run build` | PASS（约 8.7s） |
| ESLint | — | NOT_RUN：仓库未提供 ESLint 配置 |

## 2. Playwright E2E

- 命令：`npx playwright test`
- 结果：**162 / 162 passed**（约 2.8 分钟）
- 覆盖：32 个 spec，包含导航、响应式、主题令牌、首页信息架构、转会情报、AI 总监、数据可信度、身份治理、稳定性等。

本轮因视觉重构更新的断言（均保持原验证意图，未删除测试、未降低覆盖）：

| 文件 | 变更 |
| --- | --- |
| `v4.1-theme.spec.ts` | 令牌断言更新为 V6（`#F2F6FC` / `#142D4B` / `#172B4D` / `#E4EBF4`） |
| `v4.2-dashboard.spec.ts` | 首屏顺序更新为 Hero → KPI → 建议；选择器 `.brief` → `.advice-list`；俱乐部名以 mock 为准 |
| `uiux-2.1.spec.ts` | 「阵容综合评分」→「阵容评分」；`.risk-list` → `.risk-table` |
| `v4.0-ui.spec.ts` | 「欢迎回来 / AI 总监简报」→ 页头 +「AI 总监关键建议」；入口断言改为按钮可见 |
| `ui-v3.3.0.spec.ts` | 空状态入口改为 `.page-header` + 空状态文案 + 首个同步按钮 |
| `v4.2-density.spec.ts` | 存档/同步去重规则改为「存档在页头、同步在顶栏」 |

## 3. 业务回归重点

| 项 | 结果 | 说明 |
| --- | --- | --- |
| 游戏连接 / 同步状态 | PASS | 顶栏与侧栏使用同一真实状态，不显示虚假已同步 |
| 存档切换 | PASS | 顶栏存档选择器沿用 session store |
| 货币切换 | PASS | 顶栏币种切换保留，原始金额不变 |
| 中文姓名 | PASS | PlayerName 组件与既有测试覆盖 |
| 球员身份 | PASS | 身份复核 / 身份中心测试通过 |
| 转会数据与条款 | PASS | 2.1 交易抽屉与条款测试通过 |
| 租借 / 买断分类 | PASS | 既有转会测试通过 |
| AI 自动学习 | PASS | 学习中心与 2.1 服务测试通过 |
| 演示数据隔离 | PASS | TrustBadge 与统计口径测试通过 |

## 4. 后端

本次仅修改前端；后端 API、数据库 schema、迁移、采集逻辑未变更。
后端 pytest 与迁移兼容测试：**NOT_RUN（未受影响）**。建议合并前由 CI 再跑一次全量后端与 PostgreSQL 迁移 job。

## 5. Windows 桌面应用

- 多分辨率渲染：PASS（见响应式报告与截图）。
- 安装包构建：**NOT_RUN**（本轮未要求重新打包；如需交付需运行 `scripts/build-installer.ps1`）。
- 真实 FM27 客户端 / 存档联调：**BLOCKED（环境不可用）**。

## 6. 结论

前端测试全绿，构建通过；无删除测试、无跳过测试。真实环境验收待具备 FM27 的 Windows 环境补测。
