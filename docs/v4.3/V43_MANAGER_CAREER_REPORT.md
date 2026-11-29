# V4.3 Phase 5：经理识别与俱乐部切换报告

> 实施分支：`feature/v4.3-langgraph-director`
> 迁移版本：`e6f7a8b9c0d1`（Revises `d5e6f7a8b9c0`）
> 结论范围：代码、迁移与自动化测试均已完成并通过；真实存档的经理名与真实俱乐部切换为 **BLOCKED**（原因见 §5）。

---

## 1. 任务书要求与落地方式

| 任务书要求 | 落地实现 |
| --- | --- |
| 经理身份只来自真实证据，禁止虚构姓名 | `manager_name` 可空；只读取 Reader 写入的 `SaveEvidence.metadata_json.detail`（`manager_name` / `manager` / `human_manager`）或用户显式输入。读不到即 `manager_status='unknown'`。 |
| 识别「执教俱乐部」变化 | 以 `fm_saves.user_club_id`（唯一事实来源）为主，旧 `clubs.is_user_club` 为回退。 |
| A→B→A 是三个区间，旧区间不得被覆盖 | 新表 `manager_career_spells`：切换时只把旧区间 `is_current=False` 并写入 `end_observed_at/end_game_date`，随后追加新区间；历史区间保留原俱乐部与经理标识。 |
| 旧任务/旧诊断不能覆盖新俱乐部 | 任务 `load_context` 绑定 `career_spell`；`finalize_report` 校验区间仍是当前区间，否则降低置信度到 `low` 并警告需重新分析。诊断输入指纹新增 `career_spell_id`，区间变化必然重算。 |
| 未识别经理 → BLOCKED | `career_status().manager_verdict='blocked'` 且 `blocked_reasons=[{code:"manager_identity_unknown"}]`；编排层 warning 明确「涉及经理的归因结论标记为 BLOCKED」。 |
| 幂等 | 同一俱乐部重复导入/同步不新增区间（`action='unchanged'`）。 |
| 存档隔离 | 所有查询按 `fm_save_id` 过滤；`spell_is_current` 同时校验 `fm_save_id` 与 `is_current`。 |

---

## 2. 数据模型与迁移

新增 `manager_career_spells`：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `fm_save_id` | FK `fm_saves.id` | 存档隔离 |
| `club_id` / `club_uid` / `club_name` | int / str / str | 区间所属俱乐部快照（`club_id` 故意不加外键，与 `fm_saves.user_club_id` 一致） |
| `manager_name` | str? | NULL 表示 Reader 未提供 |
| `manager_status` | str | `known` / `unknown` |
| `season` | str? | 由可信游戏日期推导（如 `2026/27`） |
| `start_game_date` / `end_game_date` | date? | 来自 `game_clock`，无可信日期时为 NULL |
| `start_observed_at` / `end_observed_at` | datetime | 观测时间 |
| `source` | str | `import` / `manual` / `payload` / `reader` / `unknown` |
| `confidence` | str | `high`（用户显式）/`low`（Reader 证据）/`none`（未知） |
| `evidence_json` | text | 区间开闭事件链（trigger、来源、时间） |
| `is_current` | bool | 当前区间唯一标记 |

迁移 `e6f7a8b9c0d1_v43_manager_career_spells.py` 只新增本表与两个索引，不改历史迁移；
`test_v332_07/08` 的 `HEAD_REVISION` 已同步为 `e6f7a8b9c0d1`。

---

## 3. 服务与触发点

`backend/app/services/manager_career.py`

* `resolve_manager_from_evidence` / `resolve_manager_identity`：只认真实证据，绝不按存档名推断。
* `sync_career(save_id, trigger, manager_name=UNSET, source=None)`：
  * `opened` 首次建立区间；
  * `switched` 俱乐部变化（A→B→A 每次切换各新增一段）；
  * `unchanged` 同俱乐部重复同步；
  * `manager_updated` 同俱乐部但取得新的真实经理名；
  * `closed` 俱乐部被清空；
  * `unresolved` 尚无俱乐部。
* `current_spell` / `career_history` / `spell_is_current` / `career_status`。

触发点：

1. **导入完成**（`ScanImporter.import_payload`）：先同步任期，再捕获阵容诊断；两者都是旁路，异常回滚自身、不影响导入结果。
2. **手动切换俱乐部**（`PUT/DELETE /saves/{save_id}/user-club`）：切换后立即同步任期，响应返回 `career_spell`。
3. **手动同步 API**：`POST /api/v1/squad/career/sync?manager_name=...`（显式经理名标记 `source=manual`, `confidence=high`）。

查询 API：

* `GET /api/v1/squad/career` → `status`（当前俱乐部、经理身份、是否 blocked、切换次数）、`current`、`history`。

---

## 4. 编排层与诊断整合

* `AgentTaskState` 新增 `career_spell`，`new_state` 显式初始化。
* `load_context`：
  * `manager_identity` 改用 `manager_career.resolve_manager_identity`（删除旧的就地解析逻辑，避免两套能力）；
  * 返回 `career_spell`，并在 `context_loaded` 事件中携带；
  * 俱乐部未识别、经理未知均写入 warning。
* `finalize_report`：
  * 校验任务绑定的区间 ID 与当前区间一致；不一致则追加「任务执行期间执教俱乐部已变更」警告，并把最终置信度降到 `low`；
  * `report.orchestrator.career_spell` 暴露当前区间，旧报告不会被当作新俱乐部结论。
* `squad_diagnostics._collect_inputs` 增加 `career_spell_id`：即使俱乐部同名（A→B→A 回到 A），区间变化也会触发诊断重算，旧快照不会被误认为当前。

---

## 5. 验证结果

### 5.1 自动化测试

新增 `backend/tests/test_v43_manager_career.py`（6 条，全部通过）：

1. 导入建立首段区间；经理未知 → `manager_verdict='blocked'`；
2. 同俱乐部重复导入不新增区间，`sync_career` 返回 `unchanged`；
3. A→B→A 生成三段，旧段关闭、当前段唯一，`spell_is_current` 对旧段返回 False；
4. Reader 证据提供经理名后，同俱乐部同步执行 `manager_updated`，身份转为 `known`；
5. 俱乐部切换后诊断输入指纹中的 `career_spell_id` 变化并生成新快照（新俱乐部）；
6. `GET /squad/career` 与 `POST /squad/career/sync` API 正常返回并在显式经理名后更新区间。

相关回归（全部通过）：

```text
python -m pytest tests/test_v43_manager_career.py \
  tests/test_v43_diagnostics.py tests/test_v43_orchestrator.py \
  tests/test_v332_07_migration_roundtrip.py tests/test_v332_08_migration_roundtrip.py \
  tests/test_v421_migration_head_sync.py -q
```

### 5.2 真实环境验收（未伪装为通过）

| 项目 | 结果 | 说明 |
| --- | --- | --- |
| 真实存档经理名识别 | **BLOCKED** | 真实库（`C:\Users\hukun\Desktop\FM27\backend\data\scoutmind.db`）的 Reader 证据中没有经理字段；按约束保持 `unknown`，归因结论标记 BLOCKED，未用存档名或球员数据推断。 |
| 真实俱乐部切换区间 | **BLOCKED** | 真实存档 2 仅有单一 `user_club_id=17`，没有发生真实切换；A→B→A 仅由测试库验证。 |
| 真实库迁移 | **NOT_RUN** | 真实库仍为 `c3f5a1b7d9e2`；按约束只允许在副本上 `alembic upgrade head`，本阶段尚未执行（留待 Phase 8 统一验收）。 |
| 真实存档导入钩子 | **NOT_RUN** | 本阶段未向真实存档导入新报文；钩子仅由测试库覆盖。 |

---

## 6. 已知边界

* 经理身份目前只有两个真实来源：Reader 证据与用户显式输入。Reader 未上报时，任何基于「换帅导致表现变化」的归因都不会生成，只输出 BLOCKED 原因。
* 未记录的「中间短暂执教」无法还原：区间由观测时刻的俱乐部指针决定，系统不猜测未观测到的切换。
* 真实库的 `user_club_id` 若被玩家在游戏中改变但尚未导入新报文，需要一次导入或 `POST /squad/career/sync` 才能识别切换，本阶段不主动扫描游戏进程。
