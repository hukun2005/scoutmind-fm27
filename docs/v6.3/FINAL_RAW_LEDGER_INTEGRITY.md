# V6.3 FINAL 原始账本完整性

日期：2026-12-07

## 1. 五层结构

```
RawTransferObservation   原始证据（追加式、含 raw_payload_json + hash）
        ↓
Transfer                 归一化交易事实
        ↓
TransferClause           条款
        ↓
TransferPaymentInstallment 分期
        ↓
TransferEvidence         证据关联（source_record_id / 置信度 / 验证状态）
```

原始层与归一化层分离：解析器升级后可对同一原始 payload 重新解析，不覆盖证据。

## 2. 幂等与不可覆盖

`observation_key = sha256(source_type | source_record_id | transfer_status | raw_payload_hash)`

- 同一状态重复扫描 → 不新增（`existing`）。
- 状态推进（如 NEGOTIATING → COMPLETED）→ 新增快照，旧快照保留。
- 内容变化 → 新增快照。
- 唯一约束 `(fm_save_id, observation_key)` 由数据库保证。

## 3. 无 ID 记录不再静默丢弃（本次修复）

旧实现：

```python
if not source_record_id:
    continue          # 静默丢弃，读取数 > 保存数，无法对账
```

新实现：

- 用 `no-id:{payload_hash[:16]}` 合成稳定 ID；
- `verification_status = "ISOLATED"`；
- 原始 payload 完整保存；
- 计入 `isolated` / `missing_id`。

## 4. 读取数对账

```
读取总数 = 新增 + 已存在 + 失败
```

- `failed`：单条坏记录计入失败并继续整批，不中断、不伪装成已保存。
- `ObservationCounts.reconciled` 在测试与验收脚本中强制断言。

## 5. 采集健康字段

`capture_health` 现包含：

- 本轮：`incremental_discovered/created/existing/isolated/failed_count`
- 累计：`cumulative_saved_count`、`cumulative_completed_count`（按数据库真实行数统计）
- 异常：`no_id_count`、`parse_failed_count`、`source_gap_count`、`consecutive_failures`、`last_error_at`
- 状态：`monitor_status` ∈ {HEALTHY, DEGRADED, STALE, FAILED, STOPPED, UNKNOWN}

重复扫描（本轮新增 0）**不会**把累计保存数清零（已测试）。

## 6. 测试清单

| 测试 | 覆盖 |
|---|---|
| `test_missing_source_id_is_isolated_not_dropped` | 无 ID 隔离 |
| `test_bad_record_counts_as_failed_and_reconciles` | 失败对账 |
| `test_cumulative_counts_survive_rescan` | 累计不清零 |
| `test_monitor_status_degrades_then_fails` | 状态机 |
| `test_derive_monitor_status_marks_stale_after_idle` | STALE |
| `test_mark_capture_stopped` | STOPPED |
| `test_health_api_exposes_integrity_fields` | API 暴露 |
