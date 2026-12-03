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
| 类型 | FREE_UNVERIFIED 8,915 / LOAN 788 / PERMANENT 2,076（任务书 4.4 后不再有未经验证的 FREE） |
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

## 四之三、任务三补充（逐笔 AI 学习闭环）

- 账本入库按 `fm_save_id + player_uid` 幂等注册 `Player` / `PlayerInstance`，
  只写游戏原始 UID 与姓名，不推测生日/属性；同名不同 UID 不合并。
- `transfer_history.player_instance_id` 自动关联；账本同步后自动调用
  `transfer_learning.process_incremental`，生成逐笔学习事件、买卖双方画像和俱乐部关系。
- 未知币种不进入金额学习：事件金额保持空值，原始金额保留在 `evidence.fee_raw`。
- 逐笔学习回写画像时保留条款学习与账本双向画像写入的键，避免互相覆盖。
- 修复身份登记触发 flush 导致 `Transfer.currency` 误用模型默认值 `EUR` 的问题；
  真实存档复验 11,779 条记录全部保持 `UNKNOWN`。

真实存档复验（同一临时数据库脚本，重新建库执行）：

| 指标 | 真实值 |
| --- | --- |
| 首次同步（含身份登记 + 逐笔学习） | 58.2 秒 |
| 重复同步（文件未变） | 0.0 秒，`UNCHANGED` |
| 账本交易关联球员身份 | 10,732 笔 |
| 新建球员身份 | 10,705 个 |
| 逐笔学习事件 | 10,659（`CONFIRMED`，全部 `learning_eligible`） |
| 跳过事件 | 1,120 |
| 俱乐部关系 | 2,381（样本 ≥3 的 17 条） |
| 含金额的学习事件 | 0（币种 `UNKNOWN`） |

## 四之四、任务四补充（数据口径、规模与后台稳定性）

本轮审计针对“自由转会误判、金额归一化规模、后台生命周期、前端金额入口”逐项核对并修复：

| 问题 | 修复 |
| --- | --- |
| 账本把 `transfer_type` 写成大写（FREE/LOAN/PERMANENT），而价格统计口径、学习事件与前端枚举都是小写 | 落库统一小写；新增迁移 `e5f6a7b8c9d0` 修正历史行；统计 SQL 使用 `lower()`，学习/分类读取统一小写比较 |
| 自由转会判定 | 任务书 4.4：仅凭“卖方缺失 + 费用为 0”不能确认自由转会；该类记录统一标记 `free_unverified`，只有明确证据才允许 `free` |
| `normalize_save_amounts` 只处理前 5,000 条，重复调用无法前进 | `list_transfers` 增加 `offset`；归一化按稳定排序分页，直到覆盖全部交易 |
| 后台线程 stop 后立即 start 可能留下两个线程 | 引入线程代次与线程专属 stop event；stop 写入 `STOPPING` → `STOPPED` |
| 文件变化检测使用秒级 mtime，存在同秒同大小碰撞 | 指纹提升为微秒精度（`fk:v2`）；账本检查点改用 `st_mtime_ns` |
| 前端 `formatMoney` 默认按 EUR 换算，未知币种会被错误换算 | 新增 `formatMoneyFor`：非 EUR/未知币种只显示原币并标注，不套用 EUR 汇率 |
| 游戏内货币无法自动识别 | 定位并读取 FM27 `Preferences/version*/selected_currency.xml`；索引→ISO 映射未校准，返回 `UNRESOLVED`，不猜测币种 |

新增/更新测试：`test_v455_global_integrity.py`（类型小写、历史大写分类、价格统计排除、租借学习事件、未确认自由转会不按 free 学习）、
`test_v454_transfer_integrity.py`（归一化分页）、`test_v455_data_intelligence.py`（后台代次）、
`test_v455_currency_preferences.py`（偏好读取/指纹变化/不猜测币种）。

真实存档复验（同一埃弗顿存档，临时数据库）：

| 指标 | 真实值 |
| --- | --- |
| 落库类型 | free_unverified 8,915 / loan 788 / permanent 2,076（全部小写） |
| 学习事件 | `LOAN_COMPLETED` 788 / `TRANSFER_COMPLETED` 9,871 |
| 事件交易类型 | unknown 8,119 / loan 788 / permanent 1,752 |
| 价格统计 | 样本 1,203；排除 free_unverified 8,849 / loan 788 / pending 73 |
| 归一化 | 11,706 条、3 页；未知币种全部未换算（0 条数字） |
| 重复同步 | 0.0 秒，`UNCHANGED` |
| 游戏内货币偏好 | `selected_currency=7`，映射 `UNRESOLVED`，`detected_iso=null` |

## 五、尚未完成 / 限制

见 [GAPS_AND_LIMITATIONS.md](./GAPS_AND_LIMITATIONS.md)。核心限制：

1. FM27 存档不声明币种，自动识别只能 UNKNOWN；需要用户在设置中显式声明后，金额才会换算。
2. 条款触发与实际支付结果不在存档中，只能报告 `NOT_AVAILABLE`。
3. 球员身份只有 UID + 姓名，没有生日/属性；不做跨存档或同名合并。
4. 游戏内货币偏好已能读取，但整数索引 → ISO 映射缺少可验证对照表，当前返回 `UNRESOLVED`。

## 六、V4.5.5 全量任务验收（A–F）

### A. 仓库状态

| 项目 | 状态 |
| --- | --- |
| Main 最新 | `e4e378d`（V4.5.4 合并后） |
| 开发分支 | `feat/v455-overnight-data-intelligence` |
| PR | #59（Draft，未合并） |
| 合并状态 | 未合并；未直接推 main |

### B. 功能完成情况

| 功能 | 真实状态 | 依据 |
| --- | --- | --- |
| 货币自动识别 | 数据源受限（部分完成） | 已定位/读取 `selected_currency.xml=7`；索引→ISO 映射无可验证对照表 |
| 货币变化同步 | 部分完成 | 文件指纹可检测变化；映射未校准前不会切换币种 |
| 全球历史转会 | 已完成并通过真实数据验证 | 真实存档 11,779 笔（全部俱乐部，非仅执教队） |
| 自由转会判断 | 已完成并通过测试 | 任务书 4.4：`free_unverified` 8,915，无未经验证的 `free` |
| 完整合同条款 | 数据源受限 | 1,232 条条款（分期 1,042）；其余条款类型存档不提供 |
| 条款触发结果 / 实际付款 | 尚未实现（数据源缺失） | 存档无触发/付款事件 |
| AI 自动学习闭环 | 已完成并通过真实数据验证 | 10,659 个事件、2,729 个俱乐部画像、增量 checkpoint |
| 双向俱乐部画像 | 已完成 | 买方/卖方分别累计，见学习事件 |
| 后台被动读取 | 已完成 | 真实同步 34.34 秒；重复 0.0 秒 `UNCHANGED` |
| 多存档隔离 | 已完成 | 按 `save_scope_key`/`fm_save_id` 隔离，测试覆盖 |
| 大规模性能 | 已实现并有基准 | 1 万–20 万笔交易基准见 D；瓶颈为逐行写入 |

### C. 数据验证（真实存档）

- 交易 11,779（已完成 11,706 / 待生效 73）；
- 验证等级：VERIFIED 10,659 / PARTIALLY_VERIFIED 1,120；
- 类型：free_unverified 8,915 / loan 788 / permanent 2,076；
- 条款：1,232 条（READ_COMPLETE 667 / CONFIRMED_NONE 123 / TERMS_INACCESSIBLE 788 / NOT_STORED 10,201）；
- 学习事件 10,659（`LOAN_COMPLETED` 788 / `TRANSFER_COMPLETED` 9,871）；
- 去重：`source_record_id` 存档内唯一；重复同步 `UNCHANGED`，0 新增；
- 币种：UNKNOWN；归一化 11,706 条、3 页，实际换算 0 条（不猜测）。

### D. 性能验证（合成数据，独立临时库）

| 规模 | 导入 | 归一化 | 峰值内存 | 价格统计 |
| --- | --- | --- | --- | --- |
| 10,000 | 0.81s | 18.00s | 58 MB | 0.18s |
| 50,000 | 4.35s | 90.38s | 241 MB | 0.22s |
| 100,000 | 8.98s | 184.98s | 467 MB | 2.09s |
| 200,000 | 18.63s | 380.87s | 921 MB | 4.13s |

优化前后：10,000 笔归一化 27.85s → 18.00s（约 1.55×），50,000 笔 145.15s → 90.38s。
瓶颈：ORM 逐行写入与 4 个金额字段展开；耗时线性增长（约 1.9ms/行），
200,000 笔峰值内存约 0.9GB。

### E. 未完成事项与根因

1. **货币索引 → ISO 映射**：已找到真实偏好文件，但索引属于游戏数据库内部编号；
   游戏内切换货币可校准映射，本轮不做无证据猜测。下一步：记录一次“切换前/后索引 + 用户确认币种”，
   形成可验证对照表后自动切换。
2. **条款触发/实际付款**：存档无对应事件表；`NOT_AVAILABLE`，不生成任何金额。
3. **更多条款类型**（工资承担、强制/可选买断等）：当前解析器只识别 4 类；需继续在存档
   关联表中寻找证据，未找到前保持 `TERMS_UNKNOWN`。
4. **归一化性能**：可改为 `bulk_insert_mappings` 或前端分批触发；当前已分页且取消逐行 flush。

### F. 本地真实 FM27 验收

- 已在**本机真实存档**（埃弗顿，173,801,353 字节，build 27.1.0+2505117）完成只读复验；
- 已读取真实 FM27 偏好文件，但**未**在游戏内切换货币校准索引（需要用户操作游戏界面，
  Agent 不模拟点击、不干扰游戏）；
- 未在 GitHub 云端验证任何真实游戏数据；云端 CI 只验证代码与测试。
