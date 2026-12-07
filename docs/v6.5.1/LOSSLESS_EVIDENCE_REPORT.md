# LOSSLESS EVIDENCE REPORT — 原始交易证据无损保存

数据来源：真实存档只读副本 + 临时 SQLite；证据 `docs/v6.5.1/evidence/*_v651.json`。
代码：`extractor.py`、`transfer_record_discovery.py`、`raw_transfer_ledger.py`、迁移 `h4d5e6f7a8b9`。

## 1. 新增的无损证据字段

`raw_transfer_observations` 新增（纯增量迁移，不删除旧列）：

| 列 | 含义 |
|---|---|
| `section_name` | 原始分区名（`transfer_man`） |
| `row_ordinal` | 原始行序号 |
| `row_offset` | 行起始偏移 |
| `row_length` | 行长度 |
| `row_bytes_b64` | **原始行字节（Base64，可无损还原）** |
| `row_schema` | 分区 schema |
| `clause_block_b64` | 原始条款块字节（Base64） |
| `clause_block_offset/length` | 条款块在行内偏移与长度 |
| `clause_block_hash` | 条款块 SHA-256 |
| `parser_version` | 解析器版本（`v6.5.1`） |
| `reprocess_count` | 重新解析次数 |
| `last_reprocessed_at/status` | 最近重解析时间与结果 |

新增 `transfer_reprocess_runs`：每次重解析一行一条，保存状态、版本、费用、条款数、结果 JSON、错误，**新旧结果并存**。

## 2. 真实存档验收

| 指标 | 布莱顿 | 埃弗顿 |
|---|---:|---:|
| 原始观测记录 | 5,850 | 18,177 |
| **保存了原始行字节** | **5,850（100%）** | **18,177（100%）** |
| 原始字节总量 | 899,033 B | 2,829,515 B |
| 保存了条款块 | 272 | 1,986 |
| 解析器版本 | v6.5.1 | v6.5.1 |
| 读取失败 | 0 | 0 |
| 无 ID 隔离 | 0 | 0 |
| 对账 `total = created + existing + failed` | 通过 | 通过 |

## 3. 无损还原验证

- 保存测试：`base64.b64decode(row_bytes_b64) == 原始行字节`，且 `sha256 == row_sha256`（`test_v651_lossless_evidence.py`）。
- 条款块：`b64decode(clause_block_b64)` 等于原始行字节的对应切片，哈希一致。
- 哈希不符时重新解析会**失败并留证据**，不会静默接受被篡改的数据。

## 4. 重新解析（离线）

在删除存档副本之后执行 `reprocess_transfer_observations()`：

| 指标 | 布莱顿 | 埃弗顿 |
|---|---:|---:|
| 重解析总数 | 5,850 | 18,177 |
| 成功 | 5,850 | 18,177 |
| 失败 | 0 | 0 |
| 与首次解析不一致 | **0** | **0** |
| 恢复条款数 | 535 | 3,490 |

> 为保证“首次解析 = 重解析”，本版把条款解析**严格限制在本行字节内**。
> 修正前有 9 / 51 行会因读入下一行字节而产生不一致（假条款）；修正后为 0。

## 5. 边界与诚实声明

- 原始字节为 Base64 文本列，未使用二进制大对象，便于 SQLite/PostgreSQL 双兼容。
- 旧版（V6.5）已写入的观测没有 `row_bytes_b64`，重解析会跳过；**不删除、不覆盖**这些旧数据。
- 原始存档被清理后仍可重解析；但原始存档若在首次采集前就已被清理，则无法凭空恢复。
