# UIUX 2.1 执行前审计

日期：2026-12-05
仓库：`hukun2005/scoutmind-fm27`
分支：`feature/uiux-2.0-refactor`
基础 PR：#66（UIUX 2.0）
基线提交：`ab6aa0b`（UIUX 2.0 文档与截图）

## 1. 仓库与 PR 状态

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| 当前分支 | `feature/uiux-2.0-refactor` | 未直接修改 main |
| 工作区 | 干净后开始 | 本次改动全部在本分支提交 |
| PR #66 | OPEN / MERGEABLE | 作为 UIUX 2.1 的承载 PR |
| UIUX 2.0 成果 | 已合入该分支 | 令牌、深色侧栏、八中心导航、中心页签、首页/球员详情深色英雄区、截图与文档 |
| 后端 | 未修改 | 本轮只复用既有 API 与字段 |

## 2. UIUX 2.0 已完成（本轮保留）

- 设计令牌：品牌蓝 `#3478F6`、深色导航 `#14243A`、浅色画布 `#F5F7FA`。
- 应用外壳：深色侧栏 + 白色顶栏 + 八个业务中心 + 中心页签。
- 首页：AI 总监简报（5 条可追溯结论）、状态条、KPI、近期转会、快捷入口。
- 球员详情：深色英雄区、决策摘要、属性分组、成长/估值/相似成交。
- 转会情报：成交列表、费用结构、俱乐部画像、相似成交、交易决策与复盘五个页签。
- AI 转会总监：机会雷达、报价工作台、合同与条款、谈判记录、策略学习。
- 数据可信度组件 `TrustBadge` 与状态文案体系。
- Playwright 159 条 E2E、生产构建与截图脚本。

## 3. UIUX 2.0 尚未完成（本轮补齐）

1. 首页缺少“球队身价 / 合同风险 / 买入卖出资金流向”的第一屏信息层级。
2. `/transfers` 缺少标题区存档/游戏日期/同步/覆盖状态，缺少五项核心指标与右侧交易分析区。
3. 交易详情只有行内展开，缺少完整抽屉与“合同约定 / 已触发 / 已支付 / 未触发 / 未知”金额口径。
4. 数据可信度状态未覆盖“部分验证 / 未验证 / AI 推测 / 演示数据”。
5. `/transfer-director` 缺少“市场机会 / 交易决策 / AI 学习成果”三段式决策工作台。
6. 球员详情英雄区缺少身价字段。
7. 缺少 1280×800、1366×768、1440×900、1920×1080 四档截图与报告。

## 4. 本次修改文件

| 文件 | 改动 |
| --- | --- |
| `frontend/src/types/trust.ts` | 增加 `partial / unverified / ai_inferred / demo` 状态 |
| `frontend/src/utils/trust.ts` | 对应中文标签、语气与说明 |
| `frontend/src/views/DashboardView.vue` | 4 项 KPI（含球队身价）、阵容短板上移、合同风险提醒、真实资金流向 |
| `frontend/src/views/TransfersView.vue` | 标题区状态、五项指标、右侧分析区、交易详情抽屉、时间线后置 |
| `frontend/src/views/TransferDirectorView.vue` | 三段式决策工作台（真实接口数据） |
| `frontend/src/views/PlayerDetailView.vue` | 英雄区增加身价 |
| `frontend/tests/e2e/uiux-2.1.spec.ts` | 新增 3 条 UIUX 2.1 契约测试 |
| `scripts/uiux-2.1-screenshots.mjs` | 四档分辨率截图脚本 |
| `docs/uiux-2.1/*` | 本次交付文档与截图 |

## 5. 可能冲突的文件

- `TransfersView.vue`、`TransferDirectorView.vue` 是多个 PR 的高频文件；本轮没有删除任何既有分区或 API 调用。
- 未修改 `App.vue`、`navigation.ts`、`tokens.css`，避免与 UIUX 2.0 外壳或其他分支冲突。

## 6. 必须保留的业务接口与规则

- 多存档数据隔离、球员唯一 ID、FM27 中文姓名优先、游戏日期与货币。
- 历史交易保留原始币种，未知金额显示 `—`，待完成交易不进入完成统计。
- 附加条款上限不计入已支付；AI 自动学习保持后台被动读取。
- 以下接口全部保持原签名：`/transfers`、`/transfers/stats`、`/visualizations/transfer-flow`、`/squad/overview`、`/transfer-director/*`、`/transfer-learning/*`。
