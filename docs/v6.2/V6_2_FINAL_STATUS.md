# V6.2 最终状态与验收口径

## 1. 分项状态（严格按任务书 §14）

| 状态项 | 结果 | 证据 |
| --- | --- | --- |
| `SOURCE_DISCOVERED` | **YES** | 发现并盘点 `person_record_history_dt/_ls`、`person_db_changes`、`trade_man`、`contract_man`、`news`、`tc_record_man` 等此前未读结构 |
| `SOURCE_VERIFIED` | **PARTIAL** | `person_record_history_ls` 索引 100% 精确解出；`transfer_man` 当前窗口已验证；`club_join_date` 注册变更已验证。历史费用字段未验证 |
| `HISTORY_COVERAGE_VERIFIED` | **NO**（完整付费交易） | 两档已结束窗口完整付费交易为 0 / 0 与 0 / 5（残留），远低于注册变更数量 |
| `TRANSFER_CLAUSES_VERIFIED` | **NO**（历史） | 未发现可验证历史费用/条款字段；当前窗口条款沿用 V6.1 |
| `AI_LEARNING_VERIFIED` | **仅当前窗口真实交易** | 历史注册变更 `learning_eligible=False`；未校准结构未入库 |
| `HISTORY_NOT_PERSISTED` | **YES（费用/条款）** | `transfer_man` 滚动 + `trade_man` 空 + 历史结构未提供费用 |

## 2. 真实存档结论

### 布莱顿（2026-08-17）

- 2025/26 夏窗：成交 0，注册变更 10,543。
- 2025/26 冬窗：成交 0，注册变更 3,730。
- 当前窗口已完成 3,171，全部在 2026-07..08。

### 埃弗顿（2027-08-24）

- 2026/27 夏窗：成交 1（无费用），注册变更 15,272。
- 2026/27 冬窗：成交 8（5 笔有费用，部分为开局预约），注册变更 2,081。
- 当前窗口已完成 11,706，集中在 2027-05..08。

## 3. 不可读边界（必须保留）

1. 已结束窗口的成交行不在 `transfer_man`；
2. `trade_man` 为空，不能提供任何交易；
3. `person_record_history_dt` 的俱乐部/费用字段编码未校准，禁止当事实；
4. `person_db_changes` / `news` / `tc_record_man` 未找到可验证费用语义；
5. 运行时内存布局未验证，保持 `BLOCKED`。

## 4. 是否宣布“突破完成”

**不宣布完成。** 本次是：
- 数据源**发现**与结构级**验证**（索引精确）；
- 历史付费/条款来源的**精确边界报告**；
- 不伪造交易、不放宽标准、不把 CI 通过等同于游戏数据验收通过。

若后续要真正突破，需要：校准 `person_record_history_dt` 剩余字段编码，或取得经验证的运行时
历史交易对象布局，或 FM 后续版本新增历史账本。
