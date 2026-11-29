# V4.3 Phase 3：跨赛季市场知识层报告

> 任务书：§六（跨赛季转会市场知识学习）
> 分支：`feature/v4.3-langgraph-director`
> 日期：2026-11-29
> 前置：Phase 1 `V43_LANGGRAPH_ORCHESTRATOR_REPORT.md`、Phase 2 `V43_SPECIALIST_AGENTS_REPORT.md`

---

## 0. 结论摘要

| 任务书要求 | 实现 | 状态 |
| --- | --- | --- |
| 利用现有数据库建立可查询历史市场知识 | 新增 `app/services/market_knowledge.py` + `market_baseline` 工具 | PASS |
| 新赛季无数据时回退到上一赛季/更早/基准 | 三级回退链：当前赛季 → 同存档历史 → 跨存档历史；仍不足自动扩大位置/年龄范围 | PASS |
| 中位数/P25/P75/样本量/覆盖率/时间范围/来源/置信度 | 全部输出，且多币种不合并 | PASS |
| 样本不足时保留提示、降低置信度、不把估算当报价 | `sample_sufficient`、`not_a_quote`、显式 warning + 置信度上限 | PASS |
| 交易真实性分类 | 只统计 `status=completed` 且非贷款/非统计外类型；金额 NULL 保留 NULL | PASS |
| 长期知识与当前事实隔离 | 结果标记 `long_term_knowledge/is_quote=False`，不写当前俱乐部字段 | PASS |
| 真实存档验证 | 存档 2 真实数据 0 转会 → `BLOCKED`；演示存档可验证（Phase 8） | BLOCKED |

**Phase 3 总体判定：`PASS`（代码与合成数据）**；真实市场知识 `BLOCKED`——本机真实存档
没有任何转会记录，无法验证真实价格分布，未伪造任何成交。

---

## 1. 数据准入与真实性

只读 `transfer_history`，必须同时满足：

1. `status = 'completed'`：潜在、传闻、未完成、已取消、已拒绝都不进入价格统计；
2. `transfer_type NOT IN NON_STAT_TYPES`：贷款、自由转会等不计入永久转会价格样本；
3. 价格统计只用 `effective_fee IS NOT NULL` 的记录；未披露金额保持 `NULL`，绝不补 0；
4. 年龄未知的记录不会被强行归入任何年龄区间（`_in_age_band` 返回 False）。

覆盖率 = 有金额的有效样本 / 全部符合条件的已完成交易；覆盖率 < 80% 时在结果中告警。

---

## 2. 回退链与范围扩大

`market_baseline(session, save_id, criteria)`：

```text
1. 当前赛季（criteria.season，缺省取存档内最新赛季）
   └─ 样本 >= 8 → 采用
2. 同存档历史赛季（不限赛季）
   └─ 样本 >= 8 → 采用，并提示「已回退到同存档历史赛季」
3. 跨存档历史（所有存档的已完成交易）
   └─ 采用，并提示「已回退到跨存档历史」，置信度最高为 medium
4. 仍不足 → 扩大位置/年龄范围（去掉 position_group/age_band）
   └─ 若样本更多则采用，并提示「已扩大范围」
```

每一步都写入 `fallback_chain`（来源、赛季、样本量、置信度），可审计为什么用了哪批数据。

---

## 3. 输出结构

```json
{
  "sample_size": 12,
  "median": 21000000, "p25": 15000000, "p75": 28000000,
  "min": 9000000, "max": 45000000,
  "currency": "EUR", "currency_stats": {"EUR": {...}},
  "fee_coverage": 0.92,
  "total_completed": 13,
  "seasons": ["2026/27", "2025/26"],
  "season_counts": {"2026/27": 5, "2025/26": 7},
  "time_range": {"from": "2025-07-01", "to": "2026-08-31"},
  "age_range": {"min": 18, "max": 33},
  "ca_range": {"min": 120, "max": 175},
  "confidence": "medium",
  "baseline_source": "same_save_history",
  "current_season": "2026/27",
  "sample_sufficient": true,
  "fallback_chain": [...],
  "warnings": [...],
  "source": "transfer_history",
  "long_term_knowledge": true,
  "is_quote": false,
  "not_a_quote": true
}
```

置信度规则：

| 条件 | 等级 |
| --- | --- |
| 有效样本 ≥ 30 且覆盖率 ≥ 80% | high |
| 有效样本 ≥ 8 | medium |
| 有效样本 > 0 | low |
| 无有效样本 | none |
| 来源为跨存档 | 最高 medium |

---

## 4. 工具与 Agent 集成

1. **工具**：`market_baseline` 加入 `llm_planner.TOOL_SPECS`，参数为
   `season / position_group / age_band / league / club_id`，全部有 JSON Schema 约束；
   执行函数为 [tools.py](file:///C:/Users/hukun/Desktop/FM27-v43/backend/app/agents/tools.py) 的 `get_market_baseline`。
2. **自动补充**：Runtime 的 `plan` 节点在 `task_type ∈ {recruitment, price_stats}` 且工具预算允许时，
   自动追加一条 `market_baseline` 步骤，reason 固定为「跨赛季市场基准（参考，不是报价）」。
   用户无需手动选择市场分析。
3. **专业 Agent**：`TransferAnalyst` 消费 `market_baseline`，输出
   `market_baseline_source / market_current_season / market_fee_coverage / market_is_reference_only`，
   Reviewer 通过 `historical_reference_only` 检查确保历史价格不被当作当前报价。
4. **隔离**：跨存档只用于历史趋势；不读取其他存档的当前阵容、预算、教练或任务上下文。

---

## 5. 测试结果

```powershell
cd backend
python -m pytest tests/test_v43_market_knowledge.py -q     # 5 passed
python -m pytest tests/test_v333_runtime_core.py tests/test_v333_runtime_api.py `
  tests/test_v333_runtime_checkpoint.py tests/test_v43_orchestrator.py `
  tests/test_v43_specialists.py tests/test_v43_market_knowledge.py `
  tests/test_sm051_tool_schema_validation.py -q            # 44 passed
```

| 测试 | 覆盖 |
| --- | --- |
| `test_completed_and_priced_only` | pending / loan / NULL 金额全部排除；覆盖率 75% 告警；P25 线性插值正确 |
| `test_season_fallback_prefers_same_save_history` | 当前赛季 2 条 < 8 → 回退同存档历史 12 条 |
| `test_cross_save_fallback_marks_confidence_medium` | 空存档回退跨存档，置信度最高 medium |
| `test_insufficient_sample_is_low_confidence_and_explicit` | 样本不足 → low + 「不能当作真实报价」 |
| `test_runtime_price_task_adds_market_baseline_reference` | 价格任务自动追加市场基准；工具结果 `not_a_quote=true` |

---

## 6. 真实环境口径

| 项目 | 状态 | 原因 |
| --- | --- | --- |
| 真实存档市场验证 | `BLOCKED` | `scoutmind.db` 存档 2 真实数据 0 转会；存档 1 为 151 条合成数据 |
| 真实成交价格分布 | `BLOCKED` | 无真实成交记录，不做任何价格宣称 |
| 演示库存量回退验证 | `PASS`（Phase 8 执行） | 演示库 151 条转会可用于端到端回退验证 |
| 跨存档真实市场 | `NOT_RUN` | 真实库仅 2 个存档且其中一个无转会 |

---

## 7. 已知限制与下一阶段

1. 跨存档聚合包含所有存档的已完成交易；若未来需要按「联赛/版本」隔离，可在 `MarketScope` 上增加过滤。
2. 多币种不做汇率换算，只分币种输出；这是保守选择，避免引入不可追溯的汇率。
3. 位置分组使用球员**当前**位置（历史转会行没有位置快照），可能把改位置球员归错组；已在报告中作为数据限制说明。
4. **Phase 4 入口**：持续阵容诊断将复用 `market_baseline` 评估引援成本，并把诊断快照与事件触发接入
   Runtime（当前只有按需任务，没有定时/事件触发）。
