# V4.3.4 Phase 4 — Deal Table 专项审计与测试报告

## 1. 结论总览

| 能力 | 状态 | 证据类型 |
| --- | --- | --- |
| Deal Table 扫描函数真实执行 | PASS | 代码审计（`Dumper.cs` 调用链） |
| 只识别 `0x13` 为 agreed | PASS | 代码审计 + C# 探头/映射测试 |
| `0x14` 不误导入 pending | PASS | 代码审计（仅接受 0x13）+ 后端状态分离测试 |
| `0x0F` 不进入正常交易 | PASS | 代码审计（仅接受 0x13）+ 探头测试 |
| 未来生效日期 | PASS（SIMULATED） | 后端导入测试 |
| 已过生效日期不自动升级 completed | PARTIAL（有意不猜） | 后端导入测试 + 设计说明 §5 |
| 同一交易重复扫描不重复建单 | PASS（SIMULATED） | 后端导入测试 |
| 缺少交易金额保持 NULL | PASS（SIMULATED） | 后端导入测试 |
| 双方俱乐部不完整保留未知 | PASS（SIMULATED） | 后端导入测试 |
| 不同存档相同球员 UID 隔离 | PASS（SIMULATED） | 后端导入测试 |
| 不同球员相同姓名不合并 | PASS（SIMULATED） | 后端导入测试 |
| 多条交易冲突保留并标记 | PASS（SIMULATED） | 新增导入警告 + 测试 |
| 真实存档 agreed 样本验证 | NOT_RUN / BLOCKED | 无真实存档环境与有效样本 |
| 历史转会实体读取 | BLOCKED | 无可靠实体；继续 CSV/JSON 导入 |

状态含义：PASS=有实际测试证据；SIMULATED=模拟数据通过，不等同真实游戏验证；PARTIAL=部分满足；BLOCKED=缺数据源；NOT_RUN=未执行。

## 2. 上游 Deal Table 代码审计（Phase 6.1 十问）

审计文件：`third_party/FMSuperScout/src/Dumper.cs`、`Fields.cs`、`live-reader/ScoutMind.FMReader/Integration/UpstreamDumpMapper.cs`、`backend/app/ingestion/{protocol,importer}.py`、`backend/app/models.py`。

1. **扫描函数是否真的执行**：是。`Dumper.cs:593` 在导出球员后调用 `ScanAgreedTransfers(...)`，诊断计数写入 `DiagDeals/DiagDealsAgreed`。
2. **扫描范围是否完整**：对 `mem.ScanRegions` 中 `size >= 0x60` 的区域分块扫描，块间保留一条记录的重叠，避免记录跨块丢失。
3. **对象识别过滤**：要求 `+0x2C == 0xFFFFFFFF`、`+0x34 == 0x076C0001` 两个哨兵值，并且球员指针能在已解析球员表、双方球队指针能在俱乐部球队表里命中；任一不满足即丢弃。这是按形状识别，不是猜测。
4. **双方俱乐部 UID 映射缺失**：上游若球队指针无法映射到俱乐部名称，该记录直接跳过（不会伪造俱乐部）。ScoutMind 映射层若目标俱乐部不在 clubs 里，会用名称规范化 uid 补一个占位俱乐部；后端导入时若仍找不到，则 `to_club_id=NULL`、`to_club_name` 保留原始 uid（见测试）。
5. **生效日期**：`DEAL_DATE(+0x44)` 解码为年/日序（`DecodeFmDate`），格式化为 ISO；同一球员若有多条协议，保留**最早生效日期**。后端 `_upsert_agreed_transfer` 使用 `agreed.transfer_date`，缺失时依次回退 `scan.game_date`、`observed_at.date()`。
6. **重复交易**：Reader 内同一球员只保留一条最早协议；后端 `source_record_id = agreed:{uid}:{to}` 且库内 `(fm_save_id, source_record_id)` 唯一，重复扫描跳过。
7. **同一球员多个交易记录**：Reader 以最早日期为准覆盖较晚协议；后端按 `(uid, 目标俱乐部)` 分别落库，同一球员出现第二个目标时**两条都保留**并写入导入警告（本次新增）。
8. **pending 与 completed 区分**：Reader 只导出 `0x13`；`0x14`（已完成）与 `0x0F`（被拒绝）不导出。后端 agreed 归类为 `agreed`，`counts_in_stats=False`，永不进入 completed 成交统计。
9. **被拒绝报价误判**：不会。状态字节必须等于 `DEAL_STATUS_AGREED`（0x13），`0x0F` 直接被过滤；探头测试把 0x0F 视为“合法状态但不导出”。
10. **不可靠金额**：`+0x20` 金额字段**完全不导出**；后端 agreed 交易的 `base_fee/fee_paid/effective_fee` 均为 NULL，不做 0 填充，不计入任何金额统计。

## 3. 本次代码改动

`backend/app/ingestion/importer.py`（`_upsert_agreed_transfer`）：

- 新增冲突检测：同一存档、同一球员实例已存在**另一个目标俱乐部**的 agreed 交易时，保留新记录，并向导入结果追加警告
  `球员 {name} 存在多条已达成未生效交易，全部保留待核实`。
- 不改变任何状态口径、不覆盖旧记录、不新增表或字段。

## 4. 测试矩阵与结果

新增 `backend/tests/test_v434_deal_table.py`（7 项，全部通过）：

| 测试 | 覆盖矩阵项 | 断言 |
| --- | --- | --- |
| `test_agreed_transfer_imports_as_agreed_not_completed` | 0x13→agreed、缺金额 NULL、双方俱乐部 | status=agreed、类别 agreed、三个金额字段 NULL、目标俱乐部名称正确 |
| `test_past_effective_date_is_not_promoted_to_completed` | 已过生效日期 | 仍为 agreed，绝不升级 completed，日期保持原样 |
| `test_agreed_transfer_is_idempotent_across_scans` | 重复扫描 | 两次扫描只建 1 条；第二次 `pending_transfers_created=0` |
| `test_agreed_transfer_with_unknown_club_keeps_unknown` | 俱乐部不完整 | `to_club_id=None`，`to_club_name` 保留原始 uid |
| `test_agreed_transfer_is_isolated_between_saves` | 不同存档相同 UID | 两个存档各 1 条，互不跳过，实例数 2 |
| `test_same_name_players_are_not_merged` | 同名不同 UID | 两个实例、两条交易，目标俱乐部各自正确 |
| `test_second_agreed_target_keeps_both_and_flags_conflict` | 多条交易冲突 | 两条都保留、状态均 agreed、导入警告包含“多条已达成” |

既有相关测试（70 项，全部通过）：`test_status_and_events.py`（agreed 不计入成交金额）、`test_sm013_transfer_history.py`（completed/agreed/cancelled 状态域与幂等）、`test_sm_phase1.py`（agreed 排除统计）、`test_p2_data_quality.py`（适配器不把未来转会放进历史数组）、`test_ingestion.py`。

C# 侧既有证据：`LayoutAndProbeTests.cs` 用 0x13 形状记录通过 `ProbeTransfers`；`MapperTests.cs` 验证 `transferTo` 只映射为 `agreed_transfer`、不进入历史转会数组、`coverage.agreed_transfers=true`。

## 5. 已过生效日期的处理说明

Reader 读到的是游戏当前 Deal Table 状态。一条 `0x13` 记录的生效日期早于当前游戏日，只说明“协议日期已到，但 Reader 仍没有看到它变为已执行”，并不等于已完成。ScoutMind 因此：

- 不自动把 agreed 升级为 completed（没有完成证据）；
- 保留 agreed 与原始日期，继续排除在成交金额与历史引援之外；
- 该记录会在下一次真实扫描中随 Deal Table 状态自然消失或变为 `0x14`（Reader 不再导出）。

这是有意的保守口径，避免把 stale 数据伪造成历史成交。

## 6. 真实数据验证（Phase 6.2）

当前状态：**NOT_RUN / BLOCKED**。

- 已知情况：此前真实存档扫描得到 0 条 deal records；没有可复现的 `0x13` 真实样本。
- 本次没有真实 FM27 进程与存档，无法执行真实 Deal Table 验证；所有 agreed 测试均为 SIMULATED，不能写成真实游戏通过。

最小验证步骤（后续有环境时）：

1. 启动 FM27（构建 26620374 / FM27.1），进入存在“已同意、下转会窗生效”交易的存档。
2. 运行 Reader 自检与全量扫描，确认 dump 中 `coverage.agreed_transfers=true` 且相关球员有 `transferTo/transferDate`。
3. 导入后端，查询 `/api/v1/transfers/categories`：agreed 计数 >0、`known_amount=0`、`counts_in_stats=false`；查询球员状态确认 `agreed_transfer` 日期与目标俱乐部。
4. 对同一存档重复扫描，确认 agreed 不新增；切换到另一存档做 A/B/A，确认交易不串档。

## 7. 历史转会（Phase 6.5）

**BLOCKED**。上游没有可交叉验证的历史交易实体；本阶段不猜测内存偏移、不根据字符串邻接构造交易、不把球员俱乐部变化当历史成交。继续保留现有 CSV/JSON 历史转会导入通道（`/api/v1/imports/transfers/history`），只有至少两组真实存档交叉验证后，才考虑将新的历史读取能力标记为 VERIFIED。
