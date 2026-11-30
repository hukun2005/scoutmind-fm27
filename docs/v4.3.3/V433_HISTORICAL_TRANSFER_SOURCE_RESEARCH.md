# V4.3.3 历史转会数据源研究报告

日期：2026-11-30  
状态：**历史已完成转会 = BLOCKED（上游数据源缺口）**；**已达成未执行转会 = PARTIAL（真实字段已接入 pending 导入）**。  
原则：只读，不写 FM27 内存、不改存档、不猜偏移、不把未完成交易当已完成、不把未知金额写 0。

## 1. 问题回顾

用户确认埃弗顿存档存在转会记录；重新扫描（59,130 名球员、游戏日期 2027-05-01）后上游仍报
`Transferakkoorden: 0 spelers (van 0 deal-records)`，ScoutMind 协议 `transfers=0`、`coverage.transfers=false`。

## 2. 研究路径 A：上游读取器（FMSuperScout）

### 2.1 实际扫描逻辑

- [`third_party/FMSuperScout/src/Dumper.cs`](file:///C:/Users/hukun/Desktop/FM27/third_party/FMSuperScout/src/Dumper.cs#L1047-L1115) 的 `ScanAgreedTransfers` 只遍历内存中的 deal records，筛选 `DEAL_STATUS_AGREED`、`to != from`，并且只保留“尚未执行/未到生效日期”的协议，写入 `Person.TransferTo / TransferFrom / TransferDate`。
- [`Dumper.cs`](file:///C:/Users/hukun/Desktop/FM27/third_party/FMSuperScout/src/Dumper.cs#L1325-L1329) 只在 `TransferTo != null` 时输出球员级 `transferTo` / `transferDate`。
- [`Dumper.cs`](file:///C:/Users/hukun/Desktop/FM27/third_party/FMSuperScout/src/Dumper.cs#L1477-L1508) 的 `Person` 结构只有 `TransferTo / TransferFrom / TransferDate` 三个字段，**没有任何承载完整历史转会列表的结构**。
- 上游 dump 的转会相关输出仅此一处，没有“历史转会表”“转会事件流”“租借历史”函数被遗漏调用。

### 2.2 关键回答

| 问题 | 答案 |
| --- | --- |
| 为什么只得到已达成未执行交易？ | `ScanAgreedTransfers` 的设计目标就是未来协议；已完成的转会不会进入该字段 |
| 历史交易实体是否存在于上游读取器？ | 不存在独立实体/导出函数 |
| 是否有独立历史交易接口/事件列表？ | 没有 |
| 是否有双方、球员 ID、日期、金额字段？ | 只有 `transferTo`（俱乐部名）与 `transferDate`；无 `from`、无金额、无币种、无状态、无条款 |
| 能否读取租借及附加条款？ | 不能 |
| 是否存在数据结构但未映射？ | 有：球员级 `transferTo/transferDate` 被 `UpstreamDumpMapper` 直接丢弃 |
| 上游 schema 是否含转会数组？ | 不含；ScoutMind 协议才有 `transfers` 数组 |

### 2.3 本次修复：把真实存在的“已达成未执行”转会接进来

此前 [`live-reader/ScoutMind.FMReader/Integration/UpstreamDumpMapper.cs`](file:///C:/Users/hukun/Desktop/FM27/live-reader/ScoutMind.FMReader/Integration/UpstreamDumpMapper.cs#L213-L213) 固定 `transfers=[]`，同时也没有映射球员级 `transferTo/transferDate`，真实协议数据被静默丢弃。

本次修改：

- 新增 `MappingDiagnostics.AgreedTransfers` 计数；
- 球员带 `transferTo` 时输出协议字段 `agreed_transfer: { to_club_uid, transfer_date? }`，并把目标俱乐部加入 `clubs`（uid 由名称规范化得到，与后端 `ClubResolver` 同算法）；
- `coverage.agreed_transfers=true`（仅在真实存在协议时），`coverage.transfers` 仍为 `false`；
- 新增警告：“N 名球员存在已达成但未执行的转会：按 pending 交易导入，不计入历史支出，也不视为已完成。”
- `transferTo` / `transferDate` 加入已知字段集合，不再被误报为“未映射字段”。

后端早已具备对应能力，无需新建模型：

- 协议 [`backend/app/ingestion/protocol.py`](file:///C:/Users/hukun/Desktop/FM27/backend/app/ingestion/protocol.py#L238-L245) `AgreedTransferRecord`；
- 导入 [`backend/app/ingestion/importer.py`](file:///C:/Users/hukun/Desktop/FM27/backend/app/ingestion/importer.py#L1136-L1170) 以 `status="agreed"`、独立 `source_record_id` 落库，只累加 `pending_transfers_created`，不计入已完成；
- 既有测试 `test_p2_data_quality.py::test_agreed_transfer_is_not_counted_as_completed` 保证 pending 不进入价格统计。

C# 回归：`dotnet run --project live-reader/tests/ScoutMind.FMReader.Tests -c Release` → **PASS 337 · FAIL 0**（新增 1 条断言 `transferTo` 只映射为 `agreed_transfer`，历史数组仍为空）。

> 注意：这条链路来自上游真实字段，但本次没有可用的真实随附 dump 含 `transferTo`（两个真实存档均 0 条），因此**真实游戏内验证 = NOT_RUN**，测试为 SIMULATED fixture。

## 3. 研究路径 B：FM27 存档（.fm）

- 存档是“文件头 + 多个 zstd 帧”的容器；V4.3.1 的中文姓名构建器已证明可以在解压后的字节流里定位“英文字段 + 游戏渲染中文名”的记录。
- 但转会历史在存档中是关联实体（交易表 + 球员/俱乐部外键 + 事件时间），目前没有公开、可验证的字段布局说明。
- 仅靠字符串邻接推断“球员→交易→金额/日期”属于猜测，无法满足“交易双方、状态、金额、币种”交叉验证要求。
- **结论：BLOCKED。** 需要新增存档格式逆向或官方/社区维护的解析器；不得用未验证偏移上线。

## 4. 研究路径 C：运行时只读读取

- 上游的内存读取已经证明 deal records 存在（否则 `ScanAgreedTransfers` 不会工作），但只读取了 AGREED 记录。
- 若要读历史转会，需要：
  1. 找到历史交易对象的稳定类/链表根；
  2. 验证字段偏移与生命周期（比赛日推进、存档切换后指针失效）；
  3. 至少两组真实样本交叉验证（不同存档、不同俱乐部、不同年份）。
- 这些工作属于游戏内存逆向，当前没有可验证的偏移清单；直接上线会违反“不使用未经验证的内存偏移”。
- **结论：BLOCKED（未验证）。**

## 5. 统一交易数据模型（现状映射）

后端 `Transfer`（`backend/app/models.py`）与协议 `TransferRecord` 已覆盖任务书要求的字段：

| 任务书字段 | 现状 |
| --- | --- |
| `deal_id` / `source_record_id` | `Transfer.source_record_id`（含 `agreed:<uid>:<club>`） |
| `source_save_id` | `fm_save_id`（跨存档隔离） |
| `player_id` | `player_instance_id` + `player_name` |
| `from_club_id` / `to_club_id` | `from_club_id` / `to_club_id`（可为 NULL） |
| `transaction_type` | `transfer_type`（permanent/loan/free/…） |
| `transaction_status` | `status`（completed/pending/agreed/cancelled/unknown…） |
| `transfer_date` | `transfer_date`（必填） |
| `announced_date` / `effective_date` | 协议无独立字段；`transfer_date` 为当前唯一日期，未拆分 |
| `base_fee` / `add_on_fee` / `sell_on_clause` / `loan_fee` / `wage_contribution` | `base_fee` / `addons_potential` / `fee_components`（sell-on/loan 细分未建列） |
| `contract_end_date` | 球员快照 `contract_end` |
| `currency` | `currency`（默认 EUR，未知时应审查） |
| `source_type` / `evidence_status` / `confidence` | `source` / `status` / `confidence` |
| `captured_at` | `created_at` |

差距（不虚构补齐）：
- 无 `announced_date/effective_date` 拆分；
- 无 sell-on / loan fee / wage contribution 独立列；
- 未知币种当前会落到默认 `EUR`（见 TD-433-15），应在数据质量层标 `currency_unknown`，避免被当作真实欧元金额。

## 6. 数据质量规则（已落地/待落地）

已落地：
- pending 与 completed 分离（`status="agreed"` 不进入价格统计）；
- 幂等：`source_record_id = agreed:<player_uid>:<to_club_uid>`，重复扫描不重复建单；
- 存档隔离：`fm_save_id` 必填；
- 未知金额留 NULL，不写 0。

待落地（Phase 7）：
- 币种未知不得默认 EUR 参与换算；
- 同一球员跨存档不按姓名合并（已有 `instance_id`）；
- 时间顺序与状态冲突检查（agreed 日期早于游戏日期等）。

## 7. 结论

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| 历史已完成转会读取 | **BLOCKED** | 上游只扫 AGREED；存档/运行时无可验证历史交易布局 |
| 已达成未执行转会接入 | **PARTIAL** | C# 映射 + 后端 pending 导入已打通；真实含协议样本 NOT_RUN |
| 交易类型/状态区分 | PASS（代码） | pending/agreed/completed 分离，pending 不计支出 |
| 不虚构交易 | PASS | 未找到来源即保持空，不生成模拟记录 |
| 历史数据不被破坏 | PASS | 新链路只新增 agreed 行，不改历史 completed |

## 8. 需要用户提供的最小真实数据（用于把 BLOCKED 变 VERIFIED）

1. 一份**含已达成转会**的真实 dump（球员行出现 `transferTo`/`transferDate`），用于验证 PARTIAL → PASS；
2. 一份**含历史转会**的存档或上游导出（哪怕是 CSV：球员、原俱乐部、新俱乐部、日期、类型、金额、币种、状态），用于验证历史导入；
3. 若希望走运行时读取：允许对 `game_plugin.dll` 做离线只读反汇编，并提供至少两个不同存档的对照样本。

## 9. 下一步可行架构

1. 短期：接受用户提供的转会 CSV/JSON，经 `validate_transfer_row` 校验后导入（复用现有 `TransferRecord`），并标注 `source_type=user_import`、`evidence_status=observed`；
2. 中期：为 `Dumper.cs` 增加“历史转会表”扫描函数（需先逆向并交叉验证），输出 `transfers[]`；
3. 长期：在 ScoutMind 侧建立“交易来源注册表”，同一交易可来自 live dump / 存档 / 用户导入，按 `source_record_id` 去重并保留来源与置信度。

## 10. 对现有功能的影响

- 历史市场知识、俱乐部交易画像、基于历史的 AI 结论：在两个真实存档上仍为空/回退，界面必须显示“数据缺失”，不得给确定性历史结论；
- 已达成协议现在可以在转会页作为 pending 展示（有真实字段时），但不会进入“已完成支出”统计。
