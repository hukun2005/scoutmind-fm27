# V6.2 AI 学习真实性验收

## 1. 准入规则（必须同时满足）

一笔交易进入正式历史交易学习集，必须：

1. 有真实来源（`source` 非 synthetic/simulated/fixture）；
2. `status = completed`；
3. `verification_status = VERIFIED`（或满足该来源定义的已验证条件）；
4. 有可引用的交易 ID、来源记录 ID、交易日期；
5. 费用/条款未知时不得填 0，也不得编造。

历史**注册变更**只能进入独立数据集，`learning_eligible = False`，不得冒充完整转会。

## 2. 本次实际结果

| 数据类别 | 是否进入历史交易学习集 | 说明 |
| --- | :---: | --- |
| 当前窗口真实成交（`transfer_man`） | ✅ | V6.1 已实现，V6.2 未改语义 |
| 历史窗口注册变更（`club_join_date`） | ❌ | `learning_eligible=False`，`PARTIALLY_VERIFIED` |
| `person_record_history_dt` 历史记录 | ❌ | 语义未校准，未入库、未学习 |
| `person_db_changes` / `news` / `trade_man` | ❌ | 未验证，未入库、未学习 |
| 任何编造/补全费用 | ❌ | 明确禁止 |

- `GLOBAL_MARKET_DATA`：仍只接收当前窗口已验证成交。
- `MANAGED_CLUB_DATA`：同上；历史注册变更不进入。
- 历史费用/条款：不进入学习，因为 `HISTORY_NOT_PERSISTED`。

## 3. 可追溯性

- 每笔入库交易保留：`source`、`source_record_id`、`transfer_date`、`raw_payload_json`。
- 注册变更来源记录 ID 形如 `cj-<sha256前24位>`，原始证据为 `club_join_date` + 窗口。
- LLM 提示层只能引用上述真实 ID；无 ID 的历史案例不得出现在建议中。

## 4. 验收结论

- `AI_LEARNING_VERIFIED = 仅当前窗口真实交易`；
- 历史交易学习集未因本次发现而新增任何未验证数据；
- 未把注册变更、未校准结构或残留行升级为学习样本。

## 5. 回归保护

- `backend/tests/test_v61_registration_history.py` 继续断言注册变更 `learning_eligible=False`；
- 本次新增 `backend/tests/test_v62_history_sources.py` 只做只读结构校验，不写库、不开启学习。
