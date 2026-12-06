# V6.3 永久原始交易账本

## 问题

FM27 的 `transfer_man` 是**滚动账本**：窗口结束后旧交易行被清空。V6.1/V6.2 依赖历史窗口
读取，因此已结束窗口无法恢复逐笔费用。V6.3 的解法是**先捕获、后清空**。

## 五层数据结构

| 层 | 表 | 说明 |
| --- | --- | --- |
| 原始观测（追加、不可覆盖） | `raw_transfer_observations` | V6.3 新增。每笔原始交易每个状态一条快照 |
| 归一化交易 | `transfer_history` | 通过校验的已完成/待定交易 |
| 条款 | `transfer_clauses` | 分期/附加/二转等结构 |
| 分期 | `transfer_payment_installments` | 付款计划 |
| 证据 | `raw_payload_json` / `raw_payload_hash` | 原始载荷与哈希，升级后可重新解析 |

## 追加式去重

`observation_key = sha256(source_type | source_record_id | transfer_status | raw_payload_hash)`

- 同一状态、同一内容重复扫描 → 幂等，不新增；
- 状态变化（如 PENDING→COMPLETED）或内容变化 → 新增快照，旧快照保留；
- 唯一约束 `(fm_save_id, observation_key)` 保证存档隔离与幂等。

## 生命周期

原始 `transaction_status` 映射到 V6.3 统一状态（`STATUS_MAP`），原始值仍完整保存在
`raw_payload_json`。未识别状态归 `UNKNOWN`，不猜测。

## 采集健康

`capture_health` 每存档一行：`last_scan_at`、`last_success_at`、`discovered_count`、
`completed_count`、`saved_count`、`parse_failed_count`、`source_gap_count`、`scan_health`。
对外接口：`GET /transfer-ledger/capture-health`。

## 真实存档结果

| 存档 | 观测总数 | 已完成 | 谈判中 | 幂等重扫新增 | 源清空后保留 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 布莱顿 | 3,248 | 3,171 | 77 | 0 | 3,248 |
| 埃弗顿 | 11,779 | 11,706 | 73 | 0 | 11,779 |

## 实现文件

- `backend/app/services/raw_transfer_ledger.py`
- `backend/app/models.py`（`RawTransferObservation`、`CaptureHealth`）
- `backend/alembic/versions/f2a3b4c5d6e7_v63_permanent_transfer_ledger.py`
- `backend/app/services/transfer_ledger/sync.py`（`_snapshot_raw_observations`）
- `backend/tests/test_v63_raw_transfer_ledger.py`
- `backend/scripts/v63_permanent_ledger_acceptance.py`
