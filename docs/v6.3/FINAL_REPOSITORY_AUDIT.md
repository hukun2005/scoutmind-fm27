# V6.3 FINAL 仓库审计

日期：2026-12-07
仓库：`https://github.com/hukun2005/scoutmind-fm27`

## 1. 分支与 PR 实际状态

| 对象 | 状态 | 说明 |
|---|---|---|
| `main` | V6.1 基线 | 未直接改动 |
| `feature/v62-global-historical-transfer-source`（PR #78） | OPEN | V6.2 历史取证：`person_record_history_*` 等分区取证与文档 |
| `feature/v63-permanent-transfer-ledger`（PR #79） | MERGED | V6.2 数据源适配层 + V6.3 永久原始交易账本 + V6.4 采集完整性（`2026-12-06T18:02:37Z`） |
| `feature/v62-v63-integration`（PR #80） | OPEN | 整合 PR #78 取证成果，解决唯一文档冲突 |

## 2. 数据库迁移链（Alembic）

```
a7c9e1f3b5d7   (V6.1 baseline)
        ↓
e1f2a3b4c5d6   (V6.2: club_transfer_amount_months / player_season_club_history)
        ↓
f2a3b4c5d6e7   (V6.3: raw_transfer_observations / capture_health)
        ↓
g3c4d5e6f7a8   (V6.4: capture_health 增量/累计/监控状态字段)
```

- 全部为**新增式**迁移：不删表、不删列、不改既有列语义。
- 升级/降级往返已在 SQLite 上实测通过（`test_v332_07/08_migration_roundtrip.py`）。
- `test_v421_migration_head_sync.py` 保证测试常量与 Alembic head 同步，防止漏改。

## 3. 功能真实状态

| 功能 | 状态 | 证据 |
|---|---|---|
| `transfer_man` 原始交易读取（当前窗口/全俱乐部可读范围） | 已验证 | 布莱顿 3,248 条、埃弗顿 11,779 条 |
| 原始交易追加式永久快照 | 已验证 | 源清空后记录数不变；重复扫描新增 0 |
| 无 ID 交易隔离保存 | 本次修复并测试 | `test_missing_source_id_is_isolated_not_dropped` |
| 读取数对账（读取 = 新增 + 已存在 + 失败） | 本次新增并测试 | `test_bad_record_counts_as_failed_and_reconciles` |
| 采集健康（增量/累计/监控状态） | 本次新增并测试 | `test_cumulative_counts_survive_rescan` 等 |
| 后台被动同步（存档变化后自动同步） | 代码已存在并接线 | `passive_transfer/runtime.py` + `engine._sync_transfer_ledger` |
| 游戏运行时真人在场验收 | **未执行** | 无实际游戏会话记录，不以模拟冒充 |
| 逐笔历史费用/条款 | **BLOCKED_BY_SOURCE** | 见 `V6_2_HISTORICAL_TRANSFER_SOURCE_BREAKTHROUGH.md` |
| Windows 安装包验收 | **未在当前环境执行** | 见 `FINAL_CI_AND_INSTALLER_REPORT.md` |

## 4. 重复实现与冲突评估

- V6.2 有两套实现：PR #78（`fm27_transfer_forensics/history_sources.py`）与 PR #79（`historical_transfer_sources.py`）。
- 两者的新增文件几乎不重叠，唯一冲突文件是 `docs/v6.2/V6_2_HISTORICAL_TRANSFER_SOURCE_BREAKTHROUGH.md`。
- 合入方式：#79 已合并；#78 的成果经 PR #80 在其之上整合，唯一文档冲突已解决（A=取证，B=reader 突破）。
- 不删除任何一方代码；两份文档合并为一份，避免后续再次冲突。

## 5. 未提交/本地状态

- 本地开发库 `backend/data/scoutmind.db` 已升级至迁移 head（新增式，未破坏数据）。
- 未改动用户存档、`scripts/build-installer.ps1` 或本地配置。
