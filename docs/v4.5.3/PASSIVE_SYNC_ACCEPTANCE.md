# 被动同步验收（PASSIVE_SYNC_ACCEPTANCE）

## 1. 安全边界（强制）

| 检查项 | 实现 | 状态 |
|---|---|---|
| 自动切换游戏页面 | 无 | 通过 |
| 打开其他俱乐部/转会历史页 | 无 | 通过 |
| 鼠标/键盘操作 | 无 | 通过 |
| SetForegroundWindow / 抢焦点 | 无 | 通过 |
| 修改游戏内存 | 无 | 通过 |
| 修改存档 | 无（只读快照） | 通过 |
| 进程注入 | 无 | 通过 |

## 2. 工作方式

`BackgroundTransferIntelligenceEngine.tick()` 在存档文件发生变化时：

1. 生成一致性校验后的存档快照（原有能力）；
2. 读取 `transfer_man`（V4.5.3-R1 新增 `_sync_transfer_ledger`）；
3. 提取 → 验证 → 去重 → 入库 → 覆盖率 → AI 条款学习；
4. 写入检查点（复用 `passive_sync_states.checkpoint_json` 的 `transfer_ledger` 命名空间）；
5. 失败只记录 note，不中断后台线程，不影响游戏进程。

新增代码入口：

- `app/services/transfer_ledger/sync.py`：`PassiveTransferSyncSupervisor`
- `app/services/transfer_ledger/sync.py`：`PassiveTransferRuntimeReader`、
  `TransferIncrementalSyncEngine`、`TransferCheckpointManager`、
  `TransferMemoryChangeDetector`

## 3. 幂等与增量（真实验收）

对同一存档连续执行两次同步：

| 次 | created | existing | clauses | installments |
|---|---|---|---|---|
| 第 1 次 | 11,779 | 0 | 1,232 | 1,042 |
| 第 2 次 | **0** | 11,779 | 1,232 | 1,042 |

结论：重复扫描不会重复计数，符合幂等要求。

## 4. 存档隔离

- 去重键包含 `fm_save_id + source_record_id`；
- 检查点按 `save_scope_key` 隔离；
- 不同存档不会互相覆盖交易或学习样本；
- 身份不明确时不写活动事实库（沿用 V4.5.3 身份闸门）。

## 5. 性能与恢复

- 只在存档变化时读取，不做秒级全量扫描；
- 读取失败记录 note 并退避；
- 账本同步异常不会导致游戏进程异常；
- 大批量记录分块查询已存在 key（每 500 条）。

## 6. 限制（必须公开）

1. **存档驱动**：FM27 只在保存时写盘，两次保存之间的新交易不可见；
2. **运行时内存**：无验证偏移，`BLOCKED`；
3. 租借条款结构未验证；
4. 联赛名称不可解析。

因此本版本可以说“被动、只读、无界面操作地同步**已保存**的转会数据”，
**不能**说“实时内存交易捕获已完成”。

## 7. 复现

```powershell
backend\.venv\Scripts\python.exe scripts\v453r1_ledger_acceptance.py --save "<存档>"
```

证据字段：`first_sync`、`second_sync`、`first_sync.memory`。
