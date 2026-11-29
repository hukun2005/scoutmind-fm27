# V4.3.1 俱乐部自动切换与任职历史报告

日期：2026-11-29

## 一、结论

| 项目 | 状态 |
| --- | --- |
| 任职历史（区间，不覆盖） | PASS（自动化测试） |
| A→B / B→A / A→B→A | PASS（SQLite 自动化） |
| 切换后自动重建诊断上下文 | PASS（自动化测试） |
| 旧区间结果隔离 | PASS（诊断与决策绑定 `career_spell_id`） |
| 真实 FM27 A/B/A | **BLOCKED** |

## 二、实现

### 2.1 任期区间

`ManagerCareerSpell`（V4.3 既有表，无新迁移）：

- 字段：`save_id`、`club_id/uid/name`、`manager_name/status`、`season`、`start/end_game_date`、`start/end_observed_at`、`source`、`confidence`、`evidence_json`、`is_current`。
- 俱乐部变化：关闭旧区间（`is_current=false`，写 `end_observed_at/end_game_date`），开启新区间。
- 同俱乐部重复同步：不新增区间；只有获得新的真实经理名才更新。
- 同一经理不同俱乐部 / 不同经理同一俱乐部：由 `club_id + 区间` 区分，互不覆盖。

### 2.2 切换编排

新增 `manager_career.sync_career_with_context()`：

1. 调用 `sync_career()` 更新区间；
2. 若 `action ∈ {opened, switched}`，自动调用 `capture_diagnostic(trigger="club_switch" / "import")`；
3. 返回 `identity`（五状态机）。

接入点：

- `PUT /api/v1/saves/{save_id}/user-club`：切换后返回 `career_spell`、`identity`、`diagnostic`。
- `POST /api/v1/squad/career/sync`：同步后返回 `identity`。
- 导入流程继续由 `importer.py` 调用 `sync_career + capture_diagnostic`。

### 2.3 旧任务/旧结果隔离

- 诊断指纹包含 `career_spell_id`，俱乐部切换后指纹必变，旧诊断不会被当作当前诊断。
- 决策学习记录绑定 `career_spell_id`，旧区间建议由 `decision_learning` 判定不可采纳。
- API 返回 `is_current` 与 `spell_is_current()` 可用于任务完成时复核。

> 说明：Agent 任务表 `agent_tasks` 当前只有 `save_generation`，没有独立的 `context_version` 列；本轮未新增迁移。旧任务“结果发布”层面的强隔离仍依赖既有 `save_generation` 与诊断/决策的区间校验，标记为 `PARTIAL`。

## 三、关键规则落地

- 关键身份缺失（俱乐部无法解析）时：`sync_career` 关闭当前区间或返回 `unresolved`，**不会**把旧俱乐部切换成未验证新俱乐部。
- 游戏日期来自 `game_clock.resolve()`；fallback 系统时间时不写入游戏日期。
- 历史记录只追加、不覆盖。
- 切换后新俱乐部诊断包含 `club`、`manager`、`career_spell_id`、`data_version`、`diagnostic_version`。

## 四、验收测试

测试文件：`backend/tests/test_v431_identity_and_diagnostics.py`

| 编号 | 场景 | 状态 | 证据 |
| --- | --- | --- | --- |
| CL01 | A→B 自动识别并切换 | PASS（自动化） | `action=switched`，诊断俱乐部为 B |
| CL02 | B→A 正确恢复 | PASS（自动化） | 第三段区间回到 A |
| CL03 | A→B→A 历史正确 | PASS（自动化） | 3 段区间，顺序与 `is_current` 正确 |
| CL04 | 同经理不同俱乐部 | PASS（自动化） | 按区间/俱乐部隔离 |
| CL05 | 不同经理同一俱乐部 | PARTIAL | 经理来源受限；身份状态机可区分，真实数据未验证 |
| CL06 | 旧任务延迟返回不覆盖新上下文 | PARTIAL | 诊断/决策按 `career_spell_id` 隔离；Agent 任务无 `context_version` 列 |
| CL07 | 切换存档不发生跨存档污染 | PASS（既有） | 所有查询按 `save_id` |
| CL08 | 俱乐部身份无法确认不伪造成功 | PASS（自动化） | `unresolved/closed` + `PENDING_CONFIRMATION` |

定向回归：`test_v43_manager_career.py` 6 项 + 新增切换测试均通过。

## 五、真实 FM27 验收

- 需要在真实游戏中完成 A→B、B→A 并观察 Reader `user_club_uid` 变化：**BLOCKED**（本次未启动游戏交互验收）。
- 自动化测试使用真实导入链路与真实数据库结构，但不是真实 FM27 操作，不能替代真实验收。

## 六、结论

俱乐部切换的业务闭环、历史区间、诊断重建与隔离已实现并通过自动化测试；真实 FM27 A/B/A 未执行，标记 BLOCKED，Agent 任务级 `context_version` 标记 PARTIAL。
