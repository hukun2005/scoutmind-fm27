# 任务书状态矩阵（2026-12-08，V6.6.14）

对应《ScoutMind FM27 当前存档实时转会学习范围重构 + 成交明细 UI 对齐 + 历史数据清理》。
各项只按证据勾选，未达成项写明阻塞原因与下一步。

| 验收项目 | 状态 | 证据 / 原因 |
|---|---|---|
| 开档前夏窗学习 | 0 条 | 学习样本 `strict_season` + `min_date=start_game_date`；初始化跳过起始日之前结束的窗口 |
| 开档前冬窗学习 | 0 条 | 同上 |
| 当前存档交易学习 | 部分 | 只使用真实转会（排除 `fm27_club_join`）；当前数据源只有 46 条真实转会 |
| 交易归属 | 100% 可追溯 | 全部按 `fm_save_id` 隔离；注册变更按存档隔离且不参与统计 |
| 交易重复学习 | 不重复 | `transfer_history` 唯一约束 `(fm_save_id, source_record_id)` |
| 自由签约 | 已识别 | 显示「自由签约 / 自由签约（未确认费用）」 |
| 租借 | 区分 | `loan` 独立类型；免费租借金额不当作转会费 |
| 未知费用 | 不伪造 | 费用缺失显示 `—`；覆盖率按真实字段计算 |
| 费用构成 | 分离 | 基础费用 / 附加条款 / 已支付 / 潜在附加分列 |
| 成交明细 UI | 基本完成 | 覆盖率条、展开行、搜索、类型/状态/日期/费用筛选、25/50/100/200 分页 |
| 交易展开 | 完成 | 费用构成、合同剩余、证据字段（记录 ID/来源/置信度） |
| 分页 | 完成 | 25/50/100/200，页码跳转 |
| 数据来源 | 部分 | 每笔有 `source`；游戏转会历史表未被读取器覆盖 |
| 数据库迁移 | 完成 | `i5e6f7a8b9c0` 升级/回滚在临时库与真实库验证 |
| 回归测试 | 通过（定向） | 后端 59+ 项、Playwright 24 项；未跑全量后端套件 |
| CI | 未触发 | `ci.yml` 只在向 `main` 或 `codex/**` 的 PR 运行；当前工作分支是 `fix/tonight-squad-free-agents-currency` |

## 两处阻塞（需要决策）

1. **真实存档一致性（REAL_SAVE_VERIFIED）**
   读取器/数据源不包含游戏转会历史数组：`ingestion/transfer_history.py` 明确 FMSuperScout
   与 native dump 都没有历史转会；扫描协议 `transfers` 依赖读取器，而当前 FM27 构建
   `26797085` 在 `release-assets/live-reader/compatibility.json` 中未通过验证。
   结论：需要读取器支持该构建，或改用 `/imports/transfers/history` 导入真实行。
   现有差异：阿森纳 2026/27 游戏 12 转入/17 转出，应用 2/0。

2. **CI 覆盖（CI_PASSED）**
   `ci.yml` 存在但 PR 触发限定 `main`。若要让当前工作分支的 PR 也跑 CI，需要把
   `pull_request.branches` 放宽，并确认 7 个 job（全量 pytest、.NET、Postgres、Playwright）
   在本仓库稳定通过；全量 pytest 本地运行超过 20 分钟未结束，需先拆分或加超时。

## 下一步（按优先级）

1. 决策 1：是否放宽 CI 触发并接受 30 分钟级流水线；或先只对 `backend` + `frontend` 两个 job 启用。
2. 决策 2：读取器侧支持或外部导入真实转会历史；在此之前不标记 REAL_SAVE_VERIFIED。
3. 全量 e2e（当前只跑 3 个相关 spec）。
