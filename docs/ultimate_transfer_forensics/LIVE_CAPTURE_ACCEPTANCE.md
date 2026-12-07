# LIVE CAPTURE ACCEPTANCE — 未来交易自动捕获验收

## 1. 捕获链路（已实现，只读）

```
存档文件变化 (mtime_ns + size)
  → PassiveTransferSyncSupervisor.sync()           # backend/app/services/transfer_ledger/sync.py
  → extract_from_save()                            # 逐行解析 transfer_man
  → TransferIncrementalSyncEngine.apply()          # 已完成/待生效 → transfer_history（幂等）
  → raw_transfer_ledger.record_observations()      # 所有 kind 2/3 行 → raw_transfer_observations（追加式）
  → update_capture_health()                        # 健康状态与累计计数
```

关键行为：

- **幂等**：`observation_key = sha256(source_type|source_record_id|status|payload_hash)`；重复扫描 `created=0`。
- **先捕获、后清空**：即使 FM27 之后清掉旧窗口，ScoutMind 已保存原始快照。
- **不抢焦点、不模拟输入、不注入进程、不改存档**。

## 2. 本轮新增能力（V6.5）

| 项 | 之前 | 现在 |
|---|---|---|
| 捕获范围 | 仅已完成/待生效（`records`） | **所有 kind=2/3 行**（含 negotiating / cancelled / rejected / unknown） |
| 布莱顿原始观测 | 3,248 | **5,850** |
| 埃弗顿原始观测 | 11,779 | **18,177** |
| 未完成报价 | 被跳过 | 永久保存（negotiating：布莱顿 14 / 埃弗顿 67） |
| 未知费用 | `FREE_UNVERIFIED` 写 0 | 一律 NULL，`fee_state` 标注 |

证据：`evidence/*_forensics.json → transfer_rows.observation_status_counts`：

- 布莱顿：`completed 3171 / pending 77 / cancelled 2205 / rejected 19 / negotiating 14 / unknown 364`
- 埃弗顿：`completed 11706 / pending 73 / cancelled 5600 / rejected 25 / negotiating 67 / unknown 706`

读取对账：`读取 = 新增 + 已存在 + 隔离 + 失败`（`ObservationCounts.reconciled`），
无 ID 记录以 `no-id:<hash>` 合成稳定 ID 并标 `ISOLATED`，不静默丢弃。

## 3. 可重复的验收结果（真实执行）

| 验收项 | 结果 | 证据 |
|---|---|---|
| 静态读取两份真实存档 | PASS | 探针 6,584 / 21,608 行全部解析，0 行边界失败 |
| 重复扫描不重复入库 | PASS | V6.3 真实验收：第二次扫描 `created=0`（`scripts/v63_permanent_ledger_acceptance.py`） |
| 源账本清空后数据仍在 | PASS | V6.3 真实验收：给空记录后旧快照仍保留 |
| 未完成报价进入永久账本 | PASS | 本节第 2 节计数 + `test_v65_ultimate_transfer_forensics.py` |
| 未知费用不写 0 | PASS | `test_v65_...::test_repository_persists_fee_state_and_keeps_unknown_null` |
| 游戏运行中只读探测 | PASS（BLOCKED 结论） | `runtime.capability=BLOCKED`，未注入/未写内存 |

## 4. 未能验收的部分（不伪造）

| 验收项 | 状态 | 原因 |
|---|---|---|
| 用户正常游戏时**新发生**一笔真实转会并被自动捕获 | `NOT_RUN` | 验收期间游戏内未产生新的真实交易；任务书禁止伪造 |
| 游戏重启后监控自动恢复并继续采集 | `NOT_RUN` | 需要重启游戏与应用，待用户配合 |
| 存档切换识别 | `NOT_RUN` | 不得擅自切换用户当前存档 |
| 窗口结束后账本清理的实际表现 | `PARTIALLY_VERIFIED` | 只能用“给空记录”模拟，非真实跨窗游戏 |

以上均需在用户正常游戏、且真实发生交易时补测；本轮不得写成 PASS。

## 5. 健康状态语义（已实现）

`HEALTHY / DEGRADED / STALE / FAILED / STOPPED / UNKNOWN`，并记录：
最后扫描/成功时间、本轮发现/新增/已存在/隔离/失败、累计保存、已完成、
无 ID 数、解析失败数、写入失败数、连续失败次数、最近错误。

重复扫描不会把“累计保存”归零（累计值取数据库真实行数）。
