# 自动化测试报告（V4.5.7）

## 1. 新增专项测试

`backend/tests/test_v457_my_club_auto_detection.py`（7 项，全部通过）：

1. 中文俱乐部名生成不同 UID，并正确标记 `is_user_club`；
2. 读取器报文自动写 `fm_saves.user_club_id`（`payload_clubs`）；
3. `team_type` 为一线队/预备/青年队时写入 `squad_assignments`；
4. 无梯队代码的球员不写归属；
5. 同一球员跨扫描幂等更新，不重复插入；
6. 无俱乐部球员即使有梯队也不写归属；
7. 有归属时 `roster` 只算 senior（无归属回退旧行为由同一文件中的另一项覆盖）。

## 2. 读取器测试

```
dotnet run --project live-reader/tests/ScoutMind.FMReader.Tests -c Release -f net10.0-windows10.0.19041.0
PASS 379 · FAIL 0
```

新增/更新的回归点：

- `MapperTests`：`teamType` 0/5/12/25 的映射与未知值不归类；
- `coverage.team_tiers` 在有 `teamType` 时为 true；
- 原始 `team_type_code` 保留。

## 3. 后端相关回归

| 命令范围 | 结果 |
|---|---|
| `test_ingestion`、`test_datahub_engine/api`、`test_v43_manager_career`、`test_v432_context_and_fencing`、`test_v450_real_save_pipeline`、`test_v457_build_compatibility`、`test_v457_my_club_auto_detection`、`test_club_resolution`、`test_fmscout_adapter` | 113 passed |
| `test_analytics`、`test_v432_squad_development`、`test_v432_context_and_fencing`、`test_v457_my_club_auto_detection` | 42 passed |
| `test_save_identity_api`、`test_save_identity_migration`、`test_v425_live_scan`、`test_identity_switch_regression` | 34 passed |
| `test_fmscout_adapter`、`test_fmscout_real_data`、`test_v450_real_save_pipeline` | 40 passed |

## 4. 前端

```
npm run build
✓ built in 9.57 s
```

无前端代码改动；构建通过。

## 5. 全量后端套件

```
python -m pytest backend/tests -v
1,323 passed · 2 failed · 7 skipped · 27:25
```

两个失败均为 **Alembic 工作目录**问题（在仓库根目录运行时找不到 `alembic/`），
不是本次代码问题：

```
test_v329_migration.py::test_upgrade_downgrade_upgrade_preserves_existing_data
test_v332_05_2_migration.py::test_upgrade_downgrade_upgrade_preserves_data
```

在 `backend/` 目录重跑这两项 → `2 passed`。因此有效结果为 **1,325 通过 / 0 产品失败 / 7 跳过**。
完整日志见 `backend-pytest.log`。

最终修改（阵容归属按本队球员交集）之后，相关回归重跑：
`test_club_resolution`、`test_v432_squad_development`、`test_v457_my_club_auto_detection`、
`test_analytics`、`test_v450_real_save_pipeline`、`test_fmscout_adapter` → **64 passed**。

## 6. 未覆盖

- 真实关闭/重启游戏；
- 真实切换第二个存档；
- 真实经理换队；
- 租借字段（数据源不提供）。

以上均在 `known-limitations.md` 中标记。
