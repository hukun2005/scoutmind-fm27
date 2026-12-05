# V6.0.1 实施报告

## 1. 版本闸门（P0 阻断修复）

真实存档 `27.1.1+2511875` / `schema=36` 原先被 `SchemaGateError` 拒绝，导致 21,608 行读到但 0 条入库。本轮：

- 在 `schema_registry.PROFILES` 新增该 build/schema；
- 证据：真实存档 11,026,043 字节、21,608 行、0 行边界错误、前 10 行 ordinal 全部匹配、球员/买方/卖方/费用/日期可读；
- 复用与 `27.1.0+2505117` 相同的 schema 36 偏移；
- 新增测试 `test_fm27_2711_schema36_profile_is_registered`，未登记 build 仍必须被拒绝。

结果：同一真实存档从 0 条入库变为 **11,779 条入库、10,659 条学习准入**。

## 2. 最近已结束夏窗/冬窗

- `derive_recent_windows(include_open=False)` 保持；
- 未识别国家/联赛不再填“全球参考日期”，直接返回 `UNKNOWN` 和 NULL 日期；
- 新增 `trusted_game_date=True` 路径：只读存档直接读到的游戏日期可作为独立可信来源写入窗口，不依赖 `game_clock` 尚未建立的界面证据；
- 窗口国家改由真实存档经理俱乐部的 `nation_id` 解析（埃弗顿 → 139 → England），不依赖可能缺失的经理生涯记录；
- 修正冬窗赛季标签：冬窗位于赛季第二年 1-2 月，2027-01 的窗口属于 `2026/27`，与 `season_for_date()` 口径一致；旧库同日期区间的错误标签在重跑时原地修正；
- 测试覆盖：开放窗口排除、未知范围 UNKNOWN、可信存档日期、冬窗赛季标签、旧标签原地修正。

真实结果（英格兰策略，2027-08-24）：

- 2026/27 夏窗：2026-06-14 → 2026-09-01，窗口内 1 条；
- 2026/27 冬窗：2027-01-01 → 2027-02-02，窗口内 8 条；
- 状态 PARTIAL，未虚报 COMPLETED。

## 3. 每存档初始化状态

`initialize_market()` 现在：

1. 读取该存档既有初始化状态；
2. `COMPLETED` 且非 `resume` 时直接跳过，不重复扫描；
3. 先从当前绑定存档的只读账本同步真实交易；
4. 用真实游戏日期建立最近两个已结束窗口；
5. 写入 `TransferLearningSession.cursor_json["window_initialization"]`：
   - save_id、状态、窗口 id/赛季/起止、每窗口记录数与学习准入数；
   - 学习版本、完成时间、数据质量、原因；
6. 返回 `initialization` 与 `real_source`，状态可为 `PARTIAL / BLOCKED_BY_SOURCE / COMPLETED`。

状态不存全局布尔值，A/B 存档完全隔离；测试覆盖两存档状态隔离与 COMPLETED 跳过。

## 4. 真实采集接线与被动同步

- 被动引擎在账本同步**之后**再调用学习桥，新交易当轮即可学习；
- 账本同步后自动建立最近两个已结束窗口并记录初始化状态；
- 已 COMPLETED 的窗口不再重新进入扫描状态；
- 打包桌面端（`sys.frozen`）默认自动启动被动同步；源码/测试仍默认关闭，避免影响 CI；
- 所有路径均为只读快照，不抢焦点、不点击 UI、不写存档。

## 5. 覆盖统计修正

真实账本没有 `transfer_sources` 字典行，旧逻辑把 `source_id is None` 全部计为 imported。现在：

- `fm27_transfer_man / passive_sync / fmsave / transfer_ledger / transfer_man` 识别为自动来源；
- 真实样本结果：auto_captured 11,768、auto_verified 11,695、imported 0、unclassified 0；
- 旧的无来源记录仍保留 imported 口径，避免历史数据突变。

## 6. AI 学习验证

真实存档端到端（临时 SQLite，不触碰用户数据库）：

- 入库 11,779；
- 学习事件 10,659；
- 更新俱乐部画像 13,199；
- 算法版本 `transfer-learning-1`；
- 事件证据含 `transfer_id` 与 `source_record_id`，可追溯；
- 条款学习：1,916 条条款、1,078 条分期、940 笔交易带条款。

## 7. 测试

新增 `backend/tests/test_v601_market_closure.py`：

1. 最近已结束窗口排除开放窗口；
2. 未知范围不得猜日期；
3. 可信存档日期可用于窗口；
4. 每存档初始化隔离 + COMPLETED 不重复扫描；
5. 27.1.1/schema 36 注册且未登记 build 仍拒绝；
6. 真实账本来源计入自动采集。

已运行关联测试：

- `test_v601_market_closure.py`
- `test_v440_market_learning.py`
- `test_v446_integrity.py`
- `test_v453_passive_transfer.py`
- `test_v454_bidirectional_learning.py`
- `test_v455_global_integrity.py`
- `test_v457_release_hardening.py`
- `test_v332_07_learning.py`
- `test_v332_08_online_learning.py`

结果：全部通过。全量后端测试在后台执行，结果见 `FINAL_ACCEPTANCE.md`。
