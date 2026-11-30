# V4.3.3 智能转会决策报告

日期：2026-11-30  
状态：**需求识别 / 七维适配 / 未知成本显式化 = PASS（自动化）**；**真实历史转会驱动的决策 = BLOCKED（无历史数据）**。

## 1. 引援需求自动识别

- 端点：`GET /recruitment/needs`，服务 [`backend/app/services/recruitment_needs.py`](file:///C:/Users/hukun/Desktop/FM27/backend/app/services/recruitment_needs.py#L93-L233)。
- 依据：阵容深度、合同到期、高薪低贡献、人员过剩；输出 `critical/high/medium/low`。
- 缺失处理：预算/工资上限未知时返回 `unknown`，不补 0；无俱乐部时明确 unavailAble。
- 测试：`test_recruitment_needs_generated_from_squad`、`test_recruitment_needs_unavailable_without_club`。

## 2. 候选匹配：复用七维适配，不建第二套评分

七维权重与实现位于 [`backend/app/services/transfer_fit.py`](file:///C:/Users/hukun/Desktop/FM27/backend/app/services/transfer_fit.py#L33-L49)：

| 维度 | 权重 | 来源 |
| --- | --- | --- |
| ability_fit | 0.22 | 基础六维能力分 |
| tactical_fit | 0.16 | 位置模板（基础六维） |
| squad_need | 0.18 | 阵容深度缺口 |
| financial_fit | 0.12 | 预算 / 工资上限 |
| development_value | 0.14 | 年龄 / PA / 成长 |
| availability | 0.08 | 可用性（伤病未知时标 missing） |
| data_confidence | 0.10 | CA/PA/身价/工资覆盖 |

- 基础六维仍在 `analytics/recruitment.py`，七维在其上扩展，**没有复制评分逻辑**。
- 端点：`GET /transfer/fit/{instance_id}`；测试 `test_transfer_fit_has_seven_dimensions`、`test_transfer_fit_uses_budget_when_provided`。
- 维度缺失不补 0，返回 `value=null` 与 `missing` 原因。

## 3. 推荐展示

- 每个位置最多 3–5 名候选（服务层截断），展示姓名（中文优先）、位置、年龄、俱乐部、身价、工资、合同、综合适配、推荐理由、主要风险、数据可信度。
- 货币：前端 [`frontend/src/utils/currency.ts`](file:///C:/Users/hukun/Desktop/FM27/frontend/src/utils/currency.ts) 支持 EUR/GBP/USD/CNY/JPY；换算仅影响展示，不改变数据库原始金额与 AI 计算。汇率过期有提示。

## 4. 成本模拟

- `transfer_fit` / `renewal` 区分基础费、附加条款、工资、签字费、经纪人费、租借费、未来支出中的可验证部分；
- 未知成本保持 `null` 并附 missing 说明（`test_renewal_plan_keeps_unknown_cost_explicit`、`scenario_d`）；
- 低成本/均衡/高投入方案基于用户在 `TransferDirectorView` 的预算输入生成，预算未知时只给结构性建议。

## 5. 决策跟踪

- `decision_records` 记录建议内容、证据、时间、采纳/拒绝、后续结果；用户未采纳不自动判失败（`decision_learning`）。
- AI 无自动报价/签约/出售路径。

## 6. 真实数据约束

- 两个真实存档历史转会为 0，`market/knowledge` 返回 `not_a_quote=true`。
- 因此：
  - 基于“历史成交价”的确定性推荐 **不生成**；
  - 市场机会段落明确标注样本不足；
  - 不能把历史估值当当前身价。

## 7. 结论

| 项目 | 状态 |
| --- | --- |
| 需求识别 | PASS（自动化） |
| 七维适配 | PASS（自动化） |
| 未知成本不补 0 | PASS（自动化） |
| 货币仅展示换算 | PASS（代码 + 既有 Playwright） |
| 历史转会驱动决策 | BLOCKED（无真实历史数据） |
| 真实游戏内推荐验收 | BLOCKED（埃弗顿俱乐部上游缺失） |
