# V4.3.2 转会市场知识报告

## 1. 结论

Phase 3 的跨赛季市场知识、价格分位、俱乐部交易习惯与交易复盘在 V4.3.1 已具备主体能力；本轮补齐「年份标注」与统一 API，使「历史参考」不会被误读为「本赛季市场事实」。

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| 当前赛季 → 同存档历史 → 跨存档回退 | PASS（已有） | `market_baseline` |
| 中位数 / P25 / P75 / 样本量 / 覆盖率 | PASS（已有） | `collect_market` |
| 历史数据年份标注 | PASS（本轮） | `season_label / is_current_season / historical_reference / knowledge_scope` |
| 统一 API | PASS（本轮） | `GET /market/knowledge` |
| 俱乐部交易习惯 | PASS（已有） | `transfer_strategy.club_habits` + `/transfer-director/.../habits` |
| 交易复盘（ROI） | PASS（已有） | `analytics/roi` + `/transfers/{id}/roi` |
| 候选交易不当作成交 | PASS（已有） | `collect_market` 仅统计 `completed` + 金额已披露 |

## 2. 本轮改动

`services/market_knowledge.py` 的 `market_baseline` 新增：

- `season_label`：当前赛季标签（如 `2026/27`）；
- `is_current_season`：样本是否来自当前赛季；
- `historical_reference`：是否使用历史参考；
- `knowledge_scope`：`current` / `historical`。

API：`GET /api/v1/market/knowledge?season=&position_group=&age_band=&league=&club_id=&save_id=`。

返回同时保留：`baseline_source / baseline_label / fallback_chain / widened_scope / sample_sufficient / confidence / warnings / not_a_quote / long_term_knowledge`。

## 3. 数据边界

- 只统计 `status=completed` 且 `effective_fee` 非空的交易；租借、自由转会、附加条款、未完成与传闻分开处理。
- 多币种不合并：给出 `currency_stats`，不虚构汇率。
- 跨存档样本即使置信度高，也降为 medium，避免与当前存档事实等同。
- 历史参考始终 `not_a_quote=True`，不能冒充 FM27 当前身价或报价。
- 合成测试数据（`synthetic_fixture`）不得进入真实存档市场知识。

## 4. 测试

新增 `backend/tests/test_v432_market_knowledge.py`（4 条，PASS）：

1. 当前赛季无样本时回退到同存档历史，并标注 `historical_reference=True`、保留历史赛季。
2. 当前赛季样本充足时标注 `is_current_season=True`。
3. 无数据时 `sample_size=0`、`median=None`、`confidence=none`，不补 0。
4. `/market/knowledge` API 返回相同口径。

回归：`tests/test_v43_market_knowledge.py` 全过（共 10 条含新增）。

## 5. 未完成 / BLOCKED

- 真实 FM27 历史转会数据验证：BLOCKED（无真实游戏环境）。
- 在线汇率：无可靠来源，保持手工/快照口径。
- 转会传闻：数据源不提供，不生成。
