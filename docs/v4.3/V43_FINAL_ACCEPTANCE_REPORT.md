# V4.3 Phase 8：全量测试与真实环境验收报告

> 实施分支：`feature/v4.3-langgraph-director`
> 最终迁移 HEAD：`f7a8b9c0d1e2`
> 结论：后端全量测试与前端构建通过；真实库只在副本上完成迁移验证，真实转会学习与真实俱乐部切换按约束标 **BLOCKED**。

---

## 1. 验收清单

| 项目 | 命令 | 结果 |
| --- | --- | --- |
| 后端全量测试 | `python -m pytest -q` | **通过**：收集 948，945 passed，3 skipped，0 failed |
| 前端类型检查 | `npx vue-tsc --noEmit` | **通过** |
| 前端生产构建 | `npm run build` | **通过**（12.70s） |
| 真实库副本迁移 | 复制真实库 → `alembic upgrade head` | **通过**：`c3f5a1b7d9e2 → f7a8b9c0d1e2` |
| 副本数据完整性 | `pragma integrity_check` + 行数核对 | **通过**：`ok`，历史数据未丢失 |
| 真实库本体迁移 | — | **NOT_RUN**：按要求只允许副本验证，真实库未被修改 |
| 真实转会学习/复盘 | — | **BLOCKED**：真实存档无转会与反馈数据 |
| 真实俱乐部切换 | — | **BLOCKED**：真实存档只有单一 `user_club_id=17`，没有可验证的切换历史 |
| 浏览器 E2E | — | **NOT_RUN**：本阶段未启动后端与浏览器 |

---

## 2. 后端全量测试

```text
python -m pytest -q
948 collected, 3 skipped
exit code 0   # 无失败
```

其中新增 V4.3 测试：

| 文件 | 数量 | 覆盖 |
| --- | --- | --- |
| `tests/test_v43_orchestrator.py` | 7 | 编排、证据补充、重试、超时、报告 |
| `tests/test_v43_specialists.py` | 5 | 专业 Agent 与决策复盘 |
| `tests/test_v43_market_knowledge.py` | 5 | 跨赛季市场基线 |
| `tests/test_v43_diagnostics.py` | 5 | 阵容诊断快照与增量 |
| `tests/test_v43_manager_career.py` | 6 | 经理任期与俱乐部切换 |
| `tests/test_v43_decision_learning.py` | 7 | 建议—采纳—结果与复盘 |

### 2.1 全量测试发现并修复的回归

首次全量运行出现 3 个失败（`tests/test_club_resolution.py`）：

* `test_csv_marks_loan_in_and_out_without_guessing`（`KeyError: 'loaned_in'`）
* `test_squad_composition_reports_unknown_instead_of_free_agents`
* `test_squad_composition_unavailable_without_assignments`

使用基线提交（`1925935`）的临时 worktree 运行同一文件确认基线通过，定位为新钩子触发查询缓存陈旧：

* Phase 4 的诊断捕获在导入后调用 `squad_overview`，此时尚未设置本队；
* 随后测试/用户设置本队或导入阵容 CSV，但 `query_cache.data_revision` 只包含快照/实例/转会等 ID，
  不包含 `fm_saves.user_club_id` 与 `squad_assignments`，导致 60 秒内命中旧缓存。

修复（`backend/app/services/query_cache.py`）：把当前 `user_club_id` 与 `SquadAssignment` 最大 ID 纳入数据版本，
俱乐部切换或阵容名单变化会立即让阵容缓存失效。修复后该文件 15 条全部通过，全量 948 条无失败。

---

## 3. 真实库副本迁移验收

### 3.1 操作

1. 将真实库 `C:\Users\hukun\Desktop\FM27\backend\data\scoutmind.db`（1,081,442,304 B）复制到
   `backend/data/v43-acceptance-copy.db`；
2. 仅对副本设置 `SCOUTMIND_DATABASE_URL` 并执行 `python -m alembic upgrade head`；
3. 核验版本、表结构与数据行数；验收完成后删除副本。

### 3.2 结果

* 迁移链（12 步）全部成功：

```text
c3f5a1b7d9e2 -> e2b5c8d1f3a7 -> b8f3d2a6c1e9 -> c1a4e7f92b30 -> e7c2b9a41f60
-> a9f2c6d31b84 -> b1f4d7e82c90 -> c7d2f8a41b60 -> b8e4d1c7f2a9 -> c4d5e6f7a8b9
-> d5e6f7a8b9c0 -> e6f7a8b9c0d1 -> f7a8b9c0d1e2
```

* `alembic current` → `f7a8b9c0d1e2 (head)`；
* 新表 `squad_diagnostics`、`manager_career_spells`、`decision_records` 均创建成功且为空（无回填、无伪造数据）；
* `pragma integrity_check` → `ok`；
* 历史数据保留：

| 存档 | 名称 | user_club_id | 球员 | 转会 | 反馈 |
| --- | --- | --- | --- | --- | --- |
| 1 | 演示存档（合成） | NULL | 50,457 | 151 | 0 |
| 2 | 真实数据样本 FMSuperScout 2026-07-14 | 17 | 54,570 | 0 | 0 |

* 真实库本体 `LastWriteTime` 保持 `2026/11/29 15:25:09`，未被修改。

---

## 4. 真实环境能力边界（不伪装通过）

| 能力 | 状态 | 原因与处理 |
| --- | --- | --- |
| 真实转会市场学习 | **BLOCKED** | 真实存档 2 转会数 0、反馈数 0；不生成任何「真实学习」结论，检索层只返回数据不足。 |
| 真实决策复盘 | **BLOCKED** | 无建议/采纳/成交样本，`decision_review.status='insufficient'`。 |
| 真实经理识别 | **BLOCKED** | Reader 证据中没有经理字段，保持 `manager_status='unknown'`，不做姓名推断。 |
| 真实俱乐部切换区间 | **BLOCKED** | 真实存档只有 `user_club_id=17`，没有发生切换；A→B→A 仅由测试库验证。 |
| 真实存档导入 | **NOT_RUN** | 本阶段没有向真实存档导入新报文，避免在未确认数据源的情况下写库。 |

---

## 5. 交付物

* 代码与迁移：Phase 0–7 全部改动（未提交，等待统一提交）。
* 报告（`docs/v4.3/`）：
  * `V43_BASELINE_ARCHITECTURE_AUDIT.md`
  * `V43_LANGGRAPH_ORCHESTRATOR_REPORT.md`
  * `V43_SPECIALIST_AGENTS_REPORT.md`
  * `V43_MARKET_KNOWLEDGE_REPORT.md`
  * `V43_DIAGNOSTICS_REPORT.md`
  * `V43_MANAGER_CAREER_REPORT.md`
  * `V43_DECISION_LEARNING_REPORT.md`
  * `V43_WORKBENCH_REPORT.md`
  * 本文件
