# UIUX 2.1 发布检查清单

## 1. 功能

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| 首页信息层级（球队/赛季/KPI/AI 建议/短板/转会/合同） | PASS | 四项 KPI 含球队身价；合同风险按分桶 |
| 首页 AI 建议可跳转 | PASS | 保留 5 条简报与“查看 →” |
| 阵容短板基于真实球员数据 | PASS | `/squad/overview` 六维评分 |
| 转会趋势区分买入/卖出 | PASS | `/visualizations/transfer-flow` |
| 合同风险基于实际合同日期 | PASS | `contracts.buckets` + `contract_end` |
| 转会页标题/五项指标/筛选/表格/右侧分析 | PASS | 右侧分析基于当前页 |
| 交易详情抽屉与金额口径 | PASS | 未知 `—`，上限不计已支付 |
| 数据可信度统一 | PASS | 11 种状态，文字 + 说明 |
| AI 总监三段式工作台 | PASS | 市场机会/交易决策/学习成果 |
| 球员详情中文姓名优先 + 身价 | PASS | 既有 PlayerName + 新增身价 |
| 原有功能保留 | PASS | 八中心、五页签、报价/谈判/学习均在 |

## 2. 测试与构建

| 项目 | 状态 | 证据 |
| --- | --- | --- |
| TypeScript | PASS | `npx vue-tsc --noEmit` |
| 生产构建 | PASS | `npm run build` |
| Playwright 全量 | PARTIAL | 162 条：161 通过，1 条既有用例全量超时、单独重跑通过 |
| 业务规则回归 | PASS | 见 `UIUX_2.1_TEST_REPORT.md` |
| 后端 pytest | NOT_RUN | 本轮未修改后端；由 CI 执行 |
| CI（GitHub Actions） | 待推送后确认 | PR #66 |

## 3. 环境验收

| 项目 | 状态 |
| --- | --- |
| 真实 FM27 客户端加载存档 | BLOCKED（本机无 FM27） |
| 游戏日期/货币/中文姓名核对 | BLOCKED |
| 真实转会与条款核对 | BLOCKED |

## 4. 发布动作

- [x] 分支提交并推送
- [x] 更新 PR #66
- [ ] 等待 CI 全绿
- [ ] 合并 PR #66（用户已授权）
- [ ] 关机（用户要求，最后执行）

## 5. 未完成事项

1. 真实 FM27 环境验收（环境阻塞）。
2. 全量 E2E 的 1 条既有偶发超时，已在单独执行时通过；若 CI 复现需单独排查 Recruitment 首屏时序。
3. Windows 桌面安装包内的真实窗口拉伸未测（与第 1 项同因）。
