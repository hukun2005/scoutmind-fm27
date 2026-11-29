# V4.3 Phase 6：决策学习与历史复盘报告

> 实施分支：`feature/v4.3-langgraph-director`
> 迁移版本：`f7a8b9c0d1e2`（Revises `e6f7a8b9c0d1`）
> 结论范围：代码、迁移、API 与自动化测试已完成；真实存档的决策闭环为 **BLOCKED**（无真实转会结果，见 §5）。

---

## 1. 任务书要求与落地方式

| 任务书要求 | 落地实现 |
| --- | --- |
| 建议—采纳—结果追踪 | 新表 `decision_records`：`proposed → adopted/rejected → outcome`；`outcome` 只写用户确认的真实结果。 |
| 历史复盘 | `decision_review`：采纳率、成交率、结果分布、按置信度分层、平均成交金额；样本 `<3` 时状态 `insufficient`，不调整任何策略。 |
| 复用 `transfer_feedback` | 球员维度的结果直接调用 `transfer_director.record_feedback`，`feedback_id` 指回既有反馈行；不新建第二套学习数据。 |
| 未知金额保持 NULL | `completed` 必须有有效金额，否则拒绝；其余结果金额可为 NULL，绝不补 0。 |
| 旧俱乐部建议不得冒充当前建议 | 建议记录绑定 `career_spell_id`；采纳前校验该区间仍是当前区间，否则要求重新分析。 |
| 自动记录 AI 建议 | 编排任务完成时由 `finalize_report` 调用 `record_from_task`，记录最终建议、置信度、经理区间与任务 ID。 |
| 幂等 | `dedupe_key` = 存档 + 任务 + 主体 + 动作 + 建议内容哈希；重复记录返回已有行。 |

---

## 2. 数据模型与迁移

`decision_records` 关键字段：

| 字段 | 说明 |
| --- | --- |
| `fm_save_id` / `task_id` / `conversation_id` | 来源与存档隔离 |
| `career_spell_id` | 建议产生时的经理区间（Phase 5），用于拒绝跨俱乐部采纳 |
| `kind` / `subject_type` / `subject_id` / `subject_name` | 任务类型与建议对象（球员/阵容/通用） |
| `direction` / `action` | 买入/卖出/租借与动作键 |
| `confidence` | 建议置信度（low/medium/high） |
| `recommendation_json` | 完整建议快照（摘要、依据、警告） |
| `status` | `proposed` / `adopted` / `rejected` / `expired` |
| `outcome` / `outcome_amount` | 用户确认的真实结果与金额（未知为 NULL） |
| `feedback_id` | 复用的 `transfer_feedback` 行 |
| `dedupe_key` | 唯一约束，保证幂等 |

迁移 `f7a8b9c0d1e2_v43_decision_records.py` 只新增本表与索引；`test_v332_07/08` 的 `HEAD_REVISION` 已同步。

---

## 3. 服务与 API

`backend/app/services/decision_learning.py`

* `record_recommendation`：幂等写入建议。
* `adopt_decision`：仅 `proposed` 可采纳；区间失效时抛错（API 返回 422）。
* `record_outcome`：结果枚举与既有学习层一致；球员维度复用 `record_feedback`。
* `decision_review`：确定性统计，样本门槛 3；明确输出「只统计用户确认结果」的策略说明。
* `record_from_task`：从任务报告提取 `final_recommendation` 与 `orchestrator.career_spell`。

API（`routes_decisions.py`，已注册到 `/api/v1`）：

* `GET /decisions`：历史记录；
* `GET /decisions/review`：复盘汇总；
* `POST /decisions/{id}/adopt`：采纳；
* `POST /decisions/{id}/outcome`：记录真实结果（`outcome`、`amount`、`note`）。

编排整合：`finalize_report` 在任务提交后调用 `record_from_task`，失败回滚且不影响报告。

---

## 4. 验证结果

### 4.1 自动化测试

新增 `backend/tests/test_v43_decision_learning.py`（7 条，全部通过）：

1. 同一任务重复记录幂等，只落一行；
2. 采纳后记录真实成交 → 复用 `transfer_feedback`，`feedback_id/learning_updated` 正确；
3. `completed` 无金额被拒绝，且不写入反馈；
4. 俱乐部切换后，旧区间建议采纳被拒绝；
5. 复盘样本门槛：0 条为 `insufficient`，3 条采纳后转 `ready`；
6. `record_from_task` 正确绑定任务、区间与置信度；
7. API 全链路（列表、采纳、结果、复盘、404）。

相关回归（通过）：

```text
python -m pytest tests/test_v43_decision_learning.py tests/test_v43_manager_career.py \
  tests/test_v43_orchestrator.py tests/test_v43_specialists.py tests/test_v43_diagnostics.py \
  tests/test_v332_07_migration_roundtrip.py tests/test_v332_08_migration_roundtrip.py \
  tests/test_v421_migration_head_sync.py -q
```

### 4.2 真实环境验收（未伪装为通过）

| 项目 | 结果 | 说明 |
| --- | --- | --- |
| 真实决策闭环 | **BLOCKED** | 真实存档 2 没有任何转会/反馈数据（0 转会），无法形成「建议—采纳—成交」的真实样本；未用演示数据冒充真实结果。 |
| 真实复盘结论 | **BLOCKED** | 真实样本不足 3 条，`decision_review.status='insufficient'`，不调整策略。 |
| 真实库迁移 | **NOT_RUN** | 真实库仍为 `c3f5a1b7d9e2`；按约束只允许副本验证，留待 Phase 8。 |
| 真实任务自动记录 | **NOT_RUN** | 未在真实存档运行会改变状态的 Agent 任务；自动记录仅由测试库覆盖。 |

---

## 5. 已知边界

* 建议对象目前以任务级为主；带球员对象的结果追踪依赖调用方提供 `subject_type/subject_id/direction`，编排报告暂不自动抽取具体球员。
* 「采纳」与游戏内真实操作之间没有自动对账：用户仍需要显式记录结果（或通过既有反馈接口写入），系统不猜测结果。
* 样本门槛固定为 3，未做置信区间估计；样本足够后只展示描述性统计，不自动改动报价或阵容权重。
