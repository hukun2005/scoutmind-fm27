# FINAL ACCEPTANCE — V6.5.1 永久交易证据无损保存 + 全生命周期捕获

- 分支：`feature/v651-lossless-transfer-capture`（基于 PR #81，未合并、未覆盖）
- 基线：`feature/ultimate-transfer-forensics@0e8a2fc`（PR #81）
- 真实存档：布莱顿（2026-08-17）、埃弗顿（2027-08-24），FM `27.1.1+2511875`

## 0. 最终状态

**`READY_WITH_DECLARED_LIMITATIONS`**

- 无损原始行字节、条款块、离线重解析：**已实现并通过真实存档验收**；
- 全生命周期条款捕获：**已实现**；
- 应用重启恢复：**已验收**；
- 真实游戏内“新发生交易”的实时捕获：`NOT_RUN`（未发生真实交易，不伪造）；
- 旧窗口费用与新闻金额：仍受数据源限制（`BLOCKED_BY_SOURCE` / `NOT_AVAILABLE`）。

## 1. 逐条回答

### 1) 原始交易行是否可以无损恢复？

**是。** 每行保存 `row_bytes_b64`、偏移、长度、schema、SHA-256；
`b64decode` 后与原始行字节完全一致，哈希校验通过。
布莱顿 5,850/5,850、埃弗顿 18,177/18,177 行均保存了原始字节。

### 2) 条款原始内容是否可以无损恢复？

**是（有条款块的行）。** 保存 `clause_block_b64` + 偏移/长度/哈希；
布莱顿 272 块、埃弗顿 1,986 块。无条款块的行标 `NOT_STORED`，**不等于没有条款**。

### 3) 存档清理后是否仍能重新解析？

**是。** 验收时先删除存档副本，再执行 `reprocess_transfer_observations()`：
布莱顿 5,850 成功、埃弗顿 18,177 成功，失败 0，与首次解析不一致 **0**。

### 4) 未完成交易是否也保存完整条款？

**是。** 所有 kind=2/3 行都经过身份/费用/条款块/条款结构解析。
生命周期覆盖：COMPLETED、NEGOTIATING（状态 0/19）、CANCELLED、REJECTED、UNKNOWN。
未校准状态保持 UNKNOWN，不升级为 VERIFIED。

### 5) 是否真正捕获了一笔新的游戏内交易？

**否 / `NOT_RUN`。** 验收期间游戏内没有发生新的真实交易；
本版没有用模拟交易冒充实时捕获。

### 6) 游戏重启后是否自动恢复？

- 应用重启（数据库连接重建）：**PASS**，账本 5,850 / 18,177 行与健康状态均恢复；
- FM27 关闭/重开/同档重载：`NOT_RUN`（需用户配合，不得擅自切换存档）。

### 7) AI 是否能够从永久账本中重新学习？

**可以，但受准入约束。** 重解析写入 `transfer_reprocess_runs`，不直接生成训练样本；
只有 `verification=VERIFIED` 且 `COMPLETED` 的交易进入高可信学习；
未知费用为 NULL，未校准条款（EXTRA_BONUS、买断）标 `UNVERIFIED`，不进入高可信集。
重解析不会创建重复交易，因此不会重复产生训练样本。

### 8) 还有哪些数据源限制？

- 已被 `transfer_man` 清理的旧窗口逐笔费用：`BLOCKED_BY_SOURCE`；
- `news` 完整扫描后仍无可读金额：`NOT_AVAILABLE`；
- 运行时内存读取：`BLOCKED`（无验证布局，未注入）；
- 存档未声明货币代码：金额保留基础货币原值，不猜 GBP/EUR/USD；
- 买断/EXTRA_BONUS 语义未校准：保持 UNVERIFIED。

## 2. 代码与迁移

| 文件 | 改动 |
|---|---|
| `transfer_record_discovery.py` | 保存原始行字节；条款解析限制在本行；`parse_row_bytes()`；条款块偏移/长度 |
| `transfer_ledger/extractor.py` | `LedgerRecord`/`ObservationRecord` 携带无损证据；全生命周期共用 `_clauses_for_row()` |
| `raw_transfer_ledger.py` | 持久化 Base64 原始行/条款块/偏移/schema/解析器版本 |
| `transfer_ledger/reprocess.py` | `reprocess_transfer_observations()` + 哈希校验 + 失败留证 |
| `models.py` | 新增证据列 + `TransferReprocessRun` |
| `alembic/versions/h4d5e6f7a8b9_*.py` | 纯增量迁移（SQLite 往返已验证） |
| `scripts/v651_lossless_acceptance.py` | 真实存档无损/离线重解析验收 |
| `scripts/v651_restart_recovery.py` | 重启恢复验收 |
| `scripts/ultimate_transfer_forensics_probe.py` | news 完整扫描 |
| `tests/test_v651_lossless_evidence.py` | 无损还原 / 离线重解析 / 篡改失败留证 |

## 3. 测试

- `cd backend; python -m pytest` → 全部通过（本地全量，退出码 0）。
- 新增 V6.5.1 测试 3 项通过。
- 真实存档验收输出：`docs/v6.5.1/evidence/*.json`。

## 4. 未完成项

- 游戏内新交易实时捕获：`NOT_RUN`。
- FM27 关闭/重开恢复：`NOT_RUN`。
- 游戏内帧率影响：`NOT_MEASURED`。
- 旧窗口费用、新闻金额：受数据源限制。
