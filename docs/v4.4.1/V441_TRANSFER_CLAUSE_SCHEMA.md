# V4.4.1 交易条款结构（TransferClause）

## 表结构

`transfer_clauses`（V4.4.0 迁移 `b4c5d6e7f8a9`）：

| 字段 | 说明 |
|---|---|
| `id` | 主键 |
| `fm_save_id` | 存档隔离 |
| `transfer_id` | 关联 `transfer_history`，可空 |
| `clause_type` | 条款类型（见下） |
| `amount` | 金额；未知为 NULL |
| `currency` | 币种 |
| `percentage` | 百分比（如二转分成）；未知为 NULL |
| `trigger_condition` | 触发条件原文 |
| `payment_due_date` | 付款到期日 |
| `payment_schedule` | 付款计划原文 |
| `mandatory` | 是否强制（如强制买断） |
| `conditional` | 是否条件性 |
| `source` | 来源 |
| `confidence` | 置信度 0-1 |
| `verification_status` | VERIFIED / IMPORTED / INFERRED / UNKNOWN / REVIEW_REQUIRED |
| `raw_value` | 原始值 |
| `evidence_json` | 证据 |
| `dedupe_key` | 存档内幂等键 |

## 条款类型

`FIXED_FEE / UPFRONT / INSTALLMENT / ADDON / APPEARANCE_BONUS / GOAL_BONUS /
ASSIST_BONUS / NATIONAL_TEAM_BONUS / SELL_ON_PERCENTAGE / LOAN_FEE /
WAGE_CONTRIBUTION / OPTION_TO_BUY / OBLIGATION_TO_BUY / OTHER`

## 关键规则

1. 不同条款独立成行，禁止合并成一个总价；
2. 未知金额/比例为 NULL，不生成默认值；
3. 未记录某条款 ≠ 该条款不存在；
4. 二转分成写 `percentage`，不得写进 `amount`；
5. 条件性条款不进入“确定支出”。

## 同步入口

`app/services/transfer_clauses.py`

- `sync_from_components(session, save_id)`：从 `transfer_history` 字段 + `transfer_fee_components` 生成条款；
- `clause_counts` / `clause_history`：统计与查询；
- `club_clause_preferences(session, save_id, club_id, side)`：按买卖方统计偏好，样本不足返回 `INSUFFICIENT_SAMPLE`。

## 测试

- `test_clause_sync_is_idempotent`：重复同步不新增；
- 二转分成写入 `percentage` 而非 `amount`；
- API：`GET /api/v1/market/clauses`、`GET /api/v1/market/clauses/history`。
