# 多存档隔离验证（V4.5.7）

## 1. 隔离原则

- 所有本队数据按 `fm_save_id` 过滤；
- `fm_saves.user_club_id` 每个存档独立；
- `squad_assignments` 唯一键包含 `fm_save_id`；
- `manager_career_spells` 按存档 + 时间区间；
- 俱乐部 UID 在同一存档内稳定，但不同存档可以复用相同名称 UID；
- `context_version` 包含 `save_id` 与存档代次，旧任务不能写新存档。

## 2. 代码路径

| 数据 | 过滤键 |
|---|---|
| `user_club()` | `ClubResolver(session, save_id)` |
| `roster()` | `PlayerSnapshot.fm_save_id == save_id` 且 `club_id` |
| `senior_assignment_ids()` | `SquadAssignment.fm_save_id == save_id` |
| `sync_career()` | `ManagerCareerSpell.fm_save_id == save_id` |
| `club_context.build()` | 全部按 `save_id` |
| 导入 | `ImportJob.fm_save_id`；俱乐部 resolver 按存档 |

## 3. 自动化覆盖

既有测试覆盖（本次全量回归通过）：

- `test_save_isolation.py`
- `test_unresolved_save_isolation.py`
- `test_v329_cross_save_api.py`
- `test_sm021_save_ownership.py`
- `test_identity_switch_regression.py`
- `test_v457_my_club_auto_detection.py`（本队/阵容按存档）

## 4. 真实环境

本机数据库存在 2 个存档记录（`我的 FM27 存档` ×2），但真实游戏只载入了 1 个存档：

- **无法在真实环境中切换第二个存档做端到端验证**；
- 该场景标记为 `NOT_RUN`，不计入 PASS；
- 静态与自动化层面的隔离已通过。

## 5. 风险与结论

未发现跨存档串用。真实切换存档需要在有第二个真实存档时复验，见 `known-limitations.md`。
