# V4.5.3 最终验收报告

- 版本：ScoutMind FM27 V4.5.3
- 日期：2026-12-02
- 分支 / PR：`feat/v452-game-transfer-capture` / PR #56（在其上增量交付，未新建重复采集器）
- 交付形态：Codex 连续自主执行结果，真实 FM27 存档只读验收

## 1. 最终状态

# **BLOCKED**

原因：**FM27 的数据源不提供“全球已完成转会”记录**（无交易类型、无历史转会费、无独立交易证据），
且实时报价只覆盖执教俱乐部。被动同步引擎、身份体系、事件状态机、去重、存档隔离与学习桥
均已实现并通过真实存档验收，但“全球已完成交易进入 AI 学习”这一核心业务目标没有真实数据支撑。

按任务书定义，此情况必须标记 BLOCKED，不得因为架构完成而标记 READY。

## 2. READY 必要条件逐条核对

| # | 条件 | 结果 |
|---|---|---|
| 1 | 用户正常游戏，无需切换页面 | **通过** |
| 2 | 不操作游戏页面 | **通过** |
| 3 | 后台监控真实运行 | **通过**（进程探测 + 快照 + 增量 tick） |
| 4 | 当前存档身份可靠 | **部分通过**（显式指定=VERIFIED；多存档自动判定=AMBIGUOUS） |
| 5 | 能读取非执教俱乐部数据 | **通过**（32,452 俱乐部 / 79,535 球员 / 4,476 注册变更） |
| 6 | 能捕获真实交易事件 | **部分通过**（捕获注册变更与报价，非成交） |
| 7 | 能区分候选与已完成 | **通过**（状态机 + 证据分级） |
| 8 | 能保留真实交易证据 | **通过**（证据表 + 转换表） |
| 9 | 能自动去重与增量同步 | **通过**（第二次 tick 无重复） |
| 10 | 真实交易进入 AI 学习 | **未通过**（已验证成交 = 0） |
| 11 | 不同存档严格隔离 | **通过**（作用域键；真实三存档切换未做长跑） |
| 12 | 长时间运行稳定 | **未验证**（1/4/8 小时长跑未执行） |
| 13 | 不明显影响 FM27 性能 | **通过**（空闲 tick < 1s；变化时约 13s 解析，仅存档时发生） |
| 14 | 数据真实性与覆盖范围有报告 | **通过**（本目录 7 份文档） |

结论：10、12 未满足，5/6/4 为部分满足 → **BLOCKED**。

## 3. 已交付内容

| 模块 | 位置 |
|---|---|
| 被动同步引擎 | [`backend/app/services/passive_transfer/engine.py`](../../backend/app/services/passive_transfer/engine.py) |
| 数据源适配（fmsave 只读） | [`sources.py`](../../backend/app/services/passive_transfer/sources.py) |
| 全球交易事件状态机 | [`event_capture.py`](../../backend/app/services/passive_transfer/event_capture.py) |
| AI 学习桥 | [`learning_bridge.py`](../../backend/app/services/passive_transfer/learning_bridge.py) |
| 进程/身份/CPU 采样 | [`identity.py`](../../backend/app/services/passive_transfer/identity.py) |
| 后台线程运行时 | [`runtime.py`](../../backend/app/services/passive_transfer/runtime.py) |
| 状态与事件 API | [`backend/app/api/routes_background_sync.py`](../../backend/app/api/routes_background_sync.py) |
| 数据库表与迁移 | `backend/app/models.py`、`backend/alembic/versions/c8d9e0f1a2b3_v453_passive_transfer.py` |
| Desktop Agent 托管 | `desktop-agent/ScoutMind.Agent/AgentApplication.cs`、`BackendClient.cs` |
| 前端状态面板 | `frontend/src/components/BackgroundSyncPanel.vue` |
| 测试 | [`backend/tests/test_v453_passive_transfer.py`](../../backend/tests/test_v453_passive_transfer.py) |
| 真实验收脚本 | [`scripts/v453_passive_sync_acceptance.py`](../../scripts/v453_passive_sync_acceptance.py) |

## 4. 真实验收数据（摘要）

- 俱乐部目录：32,452；球员：79,535；合同：75,810。
- 首次同步写入：4,476 条事件（`PENDING=3,910`、`AGREED=566`），4,476 条证据与状态转换。
- 已验证成交：0；带金额：0；进入 AI 学习：0。
- 第二次 tick：`MONITORING`，无重复写入。
- 读取耗时：12.98 秒；空闲 tick < 1 秒。

详情见 [PASSIVE_SYNC_ACCEPTANCE.md](./PASSIVE_SYNC_ACCEPTANCE.md)。

## 5. 仍然缺少的能力

1. **全球已完成转会数据源**：存档无交易账本；内存无全局交易对象；报价只覆盖执教俱乐部。
2. **历史转会费与条款**：存档不存在，页面证据只覆盖执教俱乐部且需用户翻页（不作为常规路径）。
3. **多存档自动识别**：需要运行时证据（当前仅能显式指定或单一候选）。
4. **长跑与重启验收**：需要真实连续游戏时段。
5. **规模压测**：10 万级事件查询性能未测。

## 6. 后续可行方向（不违反只读约束）

1. 继续研究游戏自身是否暴露可只读的交易账本（存档新 section / 内存对象），保持 BLOCKED 直到有真实证据。
2. 把 V4.5.2 单俱乐部页面证据严格限定为“用户自愿补充的独立证据”，仅用于把候选升级为已验证，
   不作为自动采集前置条件。
3. 在真实长跑中补 1/4/8 小时稳定性与 A→B→A 存档切换验收。
4. 引入运行时存档标识（进程内存只读探测或游戏自身写出的最近存档配置），消除 AMBIGUOUS。

## 7. 诚实声明

- 本版本没有使用任何模拟数据或推测数据冒充真实全球交易。
- `verified=0`、`learned=0` 是数据源限制导致的真实结果，不是采集失败，也没有被隐藏。
- 所有计数来自数据库真实统计；候选事件不会显示成已验证交易或已学习交易。
