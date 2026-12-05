# V6.0.1 初始仓库审计

- 审计时间：2026-12-05
- 审计时 main SHA：`45de2c0cf7639d22d52f6d9312c61ca873892030`
- 审计分支：`feature/v6.0.1-market-closure`（从 main 新建，未直接改 main）
- 开放 PR：`#69 release/v6.0.0-installer`（仅版本号与安装包，未合并；已被 #71 的 6.0.1 取代并留言说明）、`#71 feature/v6.0.1-market-closure`（本次工作分支）
- 合并 PR：`#70` 六大中心页 V6 重构，已合并；合并提交 `45de2c0`
- 审计时 main 的 CI：`47529974140` 正在运行；PR #70 的六项必需检查已全部通过

## 已有能力（不重新开发）

| 能力 | 实际实现 | 结论 |
| --- | --- | --- |
| 转会窗口推导 | `backend/app/services/transfer_windows.py` | 已有，含 `include_open=False`、窗口状态机、窗口表 |
| 可信游戏日期 | `backend/app/services/game_clock.py` | 已有，含 `WindowDateEvidence` 与可信等级 |
| 只读存档交易账本 | `backend/app/services/transfer_ledger/` + `fmsave` | 已有，支持 `transfer_man` 全量行遍历、条款、分期、去重 |
| 证据验证 | `transfer_ledger/verification.py`、`market_coverage.py` | 已有，VERIFIED / PARTIALLY_VERIFIED / UNVERIFIED |
| 条款学习 | `transfer_ledger/clause_learning.py` | 已有，出场费、国际出场费、分期、二转分成、租借月费、额外奖金 |
| AI 学习 | `backend/app/services/transfer_learning.py` | 已有，增量事件、俱乐部双向画像、算法版本 |
| 被动后台同步 | `backend/app/services/passive_transfer/` | 已有，只读快照、身份绑定、检查点、CPU 节流、存档切换隔离 |
| 初始化编排 | `backend/app/services/market_initialization.py` | 已有框架，但未真正触发账本采集，且状态非每存档 |
| 后台调度 | `collection_scheduler.py`、`auto_scan.py` | 已有；自动扫描只负责 LiveReader 球员/俱乐部导入 |
| OCR/导航 | `game_transfer_history/` | 已有但受页面焦点限制，不作为本轮主路径 |
| 前端 | V6 六大中心页 | 已完成，未在本轮推倒重做 |

## 审计发现的真实缺陷

1. **版本闸门阻断当前真实存档**：FM27 已升级到 `27.1.1+2511875` / `schema=36`，但 `schema_registry` 只登记了 `27.1.0+2505117`。真实存档读到 21,608 行后，闸门关闭，`stored_transactions=0`，AI 学习为 0。
2. **初始化没有真正采集**：`initialize_market()` 只重算已有交易覆盖，未调用只读账本同步；新存档点“开始学习”也不会读取真实账本。
3. **窗口状态不是每存档**：完成标记只存在于全局/会话层，缺少每存档的窗口、样本、学习版本、完成时间快照。
4. **未识别国家/联赛时仍填参考日期**：违反“不完整范围标 UNKNOWN、不得猜日期”的要求。
5. **真实账本被误计为导入**：账本记录的 `transfer_sources` 为空，旧逻辑按 `source_id is None` 计入 imported，自动采集覆盖被低估。
6. **学习顺序晚一轮**：被动引擎先跑学习桥、后同步账本，新交易要到下一次 tick 才学习。
7. **打包桌面端不自动开启被动同步**：仅源码环境变量或用户手动点击才启动，不能做到“新存档首次载入自动初始化”。
8. **窗口国家依赖可能缺失的经理生涯记录**：`resolve_club_scope()` 取不到经理俱乐部时窗口退化为 UNKNOWN，即使存档本身有俱乐部国家。
9. **冬窗赛季标签错位**：冬窗日期被记到赛季起始年，2027-01 的窗口被标成 `2027/28`，与 `season_for_date()` 的 `2026/27` 矛盾。

## 本次修改文件

| 文件 | 原因 |
| --- | --- |
| `backend/app/services/fm27_transfer_forensics/schema_registry.py` | 登记 27.1.1+2511875 / schema 36，附本机真实样本证据 |
| `backend/app/services/market_initialization.py` | 每存档初始化状态、真实来源同步、UNKNOWN 状态、窗口内计数 |
| `backend/app/services/transfer_windows.py` | 未识别范围返回 UNKNOWN；支持显式可信存档日期；由存档 nation_id 解析国家；冬窗赛季标签与 `season_for_date()` 对齐并原地修正旧标签 |
| `backend/app/services/market_coverage.py` | 账本来源名识别为自动采集，不再误计导入 |
| `backend/app/services/passive_transfer/engine.py` | 账本同步后再学习；同步后自动建立窗口并记录状态；传递经理俱乐部国家 |
| `backend/app/services/passive_transfer/sources.py` | `SaveFacts` 记录 `managed_club_nation_id`，供窗口解析国家 |
| `backend/app/services/transfer_ledger/sync.py` | 同步结果携带真实游戏日期 |
| `backend/app/main.py` | 打包桌面端自动启动被动同步 |
| `backend/tests/test_v601_market_closure.py` | 新增 10 项收口测试（含冬窗标签与旧标签修正） |
| `backend/tests/test_v440_market_learning.py` | 更新严格窗口与 BLOCKED_BY_SOURCE 断言 |

## 明确不需要重新开发

转会窗口模型、`fmsave` 行遍历、条款解析、证据等级、AI 学习引擎、存档身份隔离、检查点、去重、CPU 节流、前端 V6 视觉系统均保留现有实现，仅做接线与缺陷修复。
