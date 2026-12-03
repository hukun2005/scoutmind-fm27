# ScoutMind FM27 V4.5.5 验收报告

- 分支：`feat/v455-overnight-data-intelligence`
- 基准 Main SHA：`e4e378d2dbcc7e9de69e5efd25ee138d1ddbfe7d`（V4.5.4 / PR #58 合并后）
- 功能提交：`97037bf179782ecc6b28bd1d2091d7804faf8e81`
- 报告回填：`b2410db16ee1bb0b6bc5bb5825e211170ead0e86`
- CI 验证提交：`98a4959fd985aea646fa3a15d05e20b0fd19d4e7`
- Draft PR：https://github.com/hukun2005/scoutmind-fm27/pull/59
- 本版本定位：在 V4.5.4 已建立的货币、账本、学习模块之上，完成**真实存档数据闭环**：
  真实存档同步、条款取证、买卖双向画像、存档币种人工证据、后台稳定性与增量性能。

## 一、本版本实际改动

| 模块 | 改动 |
| --- | --- |
| 存档币种 | 新增用户显式声明接口 `POST /api/v1/currency/save-currency/declare`；自动识别不再覆盖人工声明 |
| 金额归一化 | 新增“行内币种 → 存档币种 → 不换算”的解释链；来自存档级的币种降级为 `PARTIALLY_VERIFIED` |
| 学习闭环 | 账本同步后自动识别币种、自动归一化；条款学习扩展为**买方/卖方双向画像**（不依赖球员实例） |
| 后台同步 | 单飞锁（后台线程与手动 tick 不并发）、`stalled`/`last_tick_age_seconds` 健康指标 |
| 增量性能 | 采用文件大小 + mtime 检查点，未变化时跳过整份存档解析 |
| 审计 | 新增 `GET /api/v1/intelligence/audit`，输出转会/条款/AI/货币/后台/限制清单 |
| 数据口径 | 移除学习桥与市场统计中“未知币种默认 EUR”的隐式假设 |

## 二、真实验证（不是模拟数据）

真实存档：`hu kun-埃弗顿.fm`，173,801,353 字节，FM27 build `27.1.0+2505117`，游戏内日期 `2027-08-24`，
使用临时数据库执行，未触碰用户现有数据库。

| 指标 | 真实值 |
| --- | --- |
| 首次同步（含落库） | 21.46 秒 |
| 重复同步（文件未变） | 0.0 秒，状态 `UNCHANGED` |
| 账本记录 | 11,779（已完成 11,706 / 待生效 73） |
| 验证等级 | VERIFIED 10,659 / PARTIALLY_VERIFIED 1,120 |
| 类型 | FREE 8,915 / LOAN 788 / PERMANENT 2,076 |
| 条款记录 | 1,232 条，分期 1,042 条 |
| 条款事务状态 | READ_COMPLETE 667 / CONFIRMED_NONE 123 / TERMS_INACCESSIBLE 788 / NOT_STORED 10,201 |
| 俱乐部双向画像 | 2,729 个俱乐部 |
| 存档币种 | UNKNOWN（FM27 存档不声明币种，未猜测） |

## 三、硬性约束核对

- 未向 main 直接 push；
- 未修改 PR #57 / PR #58 的 branch、CI 或仓库保护设置；
- 未删除或跳过任何既有测试；
- 未伪造转会、金额、条款或支付结果；
- 未知币种未参与任何跨币种比较；
- 待生效交易未计入成交价格统计；
- 没有条款记录未被解释为“没有条款”。

## 四、测试与 CI

- 定向回归：`test_v455_data_intelligence.py`、`test_v454_currency*.py`、`test_v454_transfer_integrity.py`、
  `test_v454_bidirectional_learning.py`、`test_v453_passive_transfer.py`、`test_v453r1_transfer_ledger.py`、
  `test_v440_market_learning.py`、`test_v446_integrity.py` 全部通过。
- 完整 CI（PR #59，SHA `98a4959`）7 个任务全部 success：
  `Backend (pytest + migrations)`、`Upload / identity / agent isolation regressions`、
  `.NET readers and agent`、`Frontend (typecheck + build)`、`PostgreSQL migration compatibility`、
  `Playwright (governance)`、`Quality Gate (required)`。
- 说明：Draft PR 创建后 GitHub 未立即生成 `refs/pull/59/merge`，导致首轮 CI 未触发；
  在补齐合并引用后 CI 正常运行。

## 四之二、任务二补充（全球转会数据完整性）

- 同一批次内不同原始行生成相同 `source_record_id` 时，自动派生区分 ID，禁止覆盖；
  条款/分期 dedupe key 同步改写；真实存档复验 `identity_collisions = 0`。
- 账本 `pending → completed` 状态变化按原行更新；重扫不清空已验证币种。
- 同名存档按作用域隔离：不同目录的同名存档使用 `名称 #<scope>` 建立独立存档，
  防止转会/条款/学习数据跨存档污染。
- 新增测试：`tests/test_v455_global_integrity.py`（状态更新、币种保留、碰撞拆分、同名隔离）。

## 五、尚未完成 / 限制

见 [GAPS_AND_LIMITATIONS.md](./GAPS_AND_LIMITATIONS.md)。核心限制：

1. FM27 存档不声明币种，自动识别只能 UNKNOWN；需要用户在设置中显式声明后，金额才会换算。
2. 条款触发与实际支付结果不在存档中，只能报告 `NOT_AVAILABLE`。
3. 逐笔 AI 学习事件依赖 `PlayerInstance`；仅同步账本时，双向画像来自真实账本，但 event 级统计为空。
