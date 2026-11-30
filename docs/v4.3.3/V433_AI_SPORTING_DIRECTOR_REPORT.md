# V4.3.3 AI Sporting Director 报告

日期：2026-11-30  
状态：**九段式简报 = PASS（结构与证据，自动化）**；**真实 LLM 联调 = PASS（2026-11-30，智谱 GLM `glm-4-flash`）**；**真实游戏上下文 = PARTIAL（埃弗顿俱乐部上游缺失）**。

## 1. 数据输入统一

`/director/brief` 通过 `club_context` 与阵容概览/诊断聚合：当前存档、经理身份、俱乐部、联赛/赛季/游戏日期、阵容评分、合同、市场知识、可信度摘要。每个项目在返回结构中带 `evidence`、`confidence`、`gaps`，不会把缺失值写成 0。

代码：[`backend/app/api/routes_brief.py`](file:///C:/Users/hukun/Desktop/FM27/backend/app/api/routes_brief.py#L18-L27)、[`backend/app/services/director_brief.py`](file:///C:/Users/hukun/Desktop/FM27/backend/app/services/director_brief.py#L49-L151)。

## 2. 九段式结构（实际键）

| # | key | 标题 | 数据来源 |
| --- | --- | --- | --- |
| 1 | `situation` | 当前球队情况 | club_context / 阵容概览 / 最近诊断 |
| 2 | `problems` | 最重要的三个问题 | 阵容深度短板 |
| 3 | `actions` | 最优先的三个行动 | 短板 + 合同风险 |
| 4 | `recruitment` | 转会需求 | `/recruitment/needs` 同源逻辑 |
| 5 | `contract_finance` | 合同和财务风险 | 合同到期 + 工资结构 |
| 6 | `development` | 值得培养的球员 | 年龄/PA/成长 |
| 7 | `market` | 值得关注的市场机会 | 市场知识（`not_a_quote` 标注） |
| 8 | `avoid` | 暂时不建议采取的行动 | 预算/阵容/风险约束 |
| 9 | `data_trust` | 数据可信度和缺失信息 | `analytics/trust` 8 状态 |

与任务书建议的对照：Club Overview / Squad Health / Recruitment Needs / Transfer Opportunities / Contract Risks / Player Development / Financial Outlook / Recommended Actions 均已覆盖；**Tactical Fit 未单列**（战术/角色适配在当前实现中并入阵容诊断与引援评分），本轮不新增空壳章节。

## 3. 自动化证据

`backend/tests/test_v432_context_and_fencing.py`：

- `test_director_brief_has_nine_sections_with_evidence`：九段齐全且每段有证据；
- `test_brief_without_club_reports_unknown_not_zero`：无俱乐部时返回 unknown，不写 0；
- `test_context_api_and_brief_api`：上下文与简报端点一致。

## 4. LLM Provider 现状

| 项目 | 事实 | 证据 |
| --- | --- | --- |
| 开关 | `settings.agent_llm_enabled` 且必须配置 `agent_llm_api_key` 才启用 | [`llm_planner.py L430-L431`](file:///C:/Users/hukun/Desktop/FM27/backend/app/agents/llm_planner.py#L430-L431) |
| 调用 | OpenAI 兼容 chat/completions，`temperature=0`、`json_object` | [`L707-L736`](file:///C:/Users/hukun/Desktop/FM27/backend/app/agents/llm_planner.py#L707-L736) |
| 超时 | `agent_llm_timeout_seconds` | 同上 |
| 重试 | `agent_llm_max_retries`，仅对可重试错误 | 同上 |
| 失败降级 | `ProviderUnavailable` → 规则规划（deterministic） | `model_provider.py`、`nodes.py` warning |
| Usage/成本 | prompt/completion tokens + 单价估算 | [`L695-L704`](file:///C:/Users/hukun/Desktop/FM27/backend/app/agents/llm_planner.py#L695-L704) |
| 参数校验 | 未知键/禁用作用域参数/NaN/Inf 拒绝 | [`L434-L460`](file:///C:/Users/hukun/Desktop/FM27/backend/app/agents/llm_planner.py#L434-L460) |
| 日志脱敏 | 未在日志中输出 API Key；错误仅给状态码/摘要 | 代码审查 |

**区分**：
- Provider implemented：是；
- Provider configured：是（本地 `backend/.env`，智谱 OpenAI 兼容端点 `https://open.bigmodel.cn/api/paas/v4`，模型 `glm-4-flash`；`glm-4.7-flash` 当前返回 429/1305，已降级为可用模型）；
- Live API tested：**PASS**。直连探针返回 200 且 JSON 模式可用（usage 87/22）；真实 Agent 任务 `628bade6-0ff1-4f35-b705-558516d09768` 完成，`mode=llm-planned`、`model_id=glm-4-flash`、2 次工具调用、报告含 evidence/citations，未走规则降级。

## 5. 专业分析与交叉验证

- 专业模块（阵容、战术、引援、财务、发展）输出进入 `specialists` 与 `cross_validation`，最终结论置信度取“计算层”和“编排层证据”的较低者。
- 决策复盘 `decision_review` 与建议一起返回，用户未采纳不会被自动判为失败。

## 6. 自动行动边界

- AI 只产出分析、比较、建议、追踪、复盘；报价/签约/出售/解约/改存档/改内存没有任何自动执行路径。
- 所有不可逆操作必须由用户在游戏内决定。

## 7. 结论

- 建议可以基于当前真实存档上下文；无俱乐部/无历史转会时，`market` 与 `contract_finance` 明确标注缺失与 `not_a_quote`。
- 真实埃弗顿阵容因上游不提供俱乐部字段仍 BLOCKED；LLM 已完成真实联调（`glm-4-flash`），由于当前激活存档未确认本队，联调报告正确标注“俱乐部未确认/经理未知”，未编造结论。
