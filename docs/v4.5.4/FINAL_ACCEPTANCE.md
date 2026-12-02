# ScoutMind FM27 V4.5.4 验收报告

> 本报告只陈述已在本分支执行并有证据的结果。没有真实存档/真实支付数据的地方
> 明确写"不可读取"或"UNKNOWN"，不以预测值代替事实。

## 0. 交付索引

| 项 | 结果 |
| --- | --- |
| 新分支 | `feat/v454-currency-ai-learning` |
| 初始基准 Main SHA | `6555a8c2286a694925413487f7d3a8ea95c4ba88` |
| 基准来源 | 执行时 GitHub 最新 `main`（未从 PR #57 head 创建） |
| PR #57 合并后的 Main | `a99718dea33b8662c6d85b2acf84fb70bce02310`（开发期间 PR #57 被合并，本分支已同步并解决冲突） |
| 迁移 revision | `d4e5f6a7b8c9`（down_revision `d3f1a2b4c5e6`，单 head） |
| 初始提交 | `801bb134ed3f73d8ac47a7320a1233f817e6f93d` |
| Draft PR | https://github.com/hukun2005/scoutmind-fm27/pull/58 |

## 1. 货币系统架构

详见 `CURRENCY_ENGINE.md`。三层数据严格分离：

1. 原始金额与原始币种：`transfer_history` / `transfer_clauses`，**本分支没有任何写回逻辑**；
2. 用户显示币种：`currency_display_preferences`，切换只影响展示；
3. AI 归一化币种：`currency_conversions`（EUR 基准，带汇率、日期、来源、快照 id、可信度）。

## 2. 支持的货币

EUR、GBP、USD、CNY、JPY、KRW、BRL、ARS、TRY、CHF、SEK、NOK、DKK、PLN、MXN、CAD、AUD、INR。
前后端清单一致，CI 的 Typecheck 与后端测试共同守卫。

## 3. 原始货币识别结果

- 识别逻辑：`app/services/currency/detection.py`；证据来源为真实交易的币种字段、
  用户输入预算、结构化条款币种；**货币符号只作参考，不能单独作为识别依据**。
- 本仓库/CI 不附带真实 FM27 存档，因此"当前真实存档币种"无法在本报告中给出具体值。
  本分支提供 `GET /api/v1/currency/save-currency` 与 `POST .../detect`，在用户真实存档上
  返回 `CONFIRMED / DETECTED / CONFLICT / UNKNOWN` 及完整证据。
- 合成数据验证：单一币种（GBP）→ `CONFIRMED/DETECTED`；EUR+GBP 混合 → `CONFLICT` 且
  `currency=null`；无数据 → `UNKNOWN`。三种情况均有自动化测试。
- 未识别（UNKNOWN/CONFLICT）时 `cross_currency_allowed=false`，不参与跨币种比较。

## 4. 历史汇率能力

- 快照按 `base_currency + effective_date + source` 唯一，重复刷新幂等；
- 历史交易只使用 `effective_date <= 交易日期` 的最近快照；没有则 `RATE_UNAVAILABLE`，
  保留原始金额（测试覆盖"早于第一份快照"场景）；
- 交叉换算（USD→CNY、GBP→EUR）先折回 EUR 再换目标，全程 Decimal；
- 过期阈值 7 天，`stale=true` 提示但仍可离线使用；
- 在线刷新失败返回 502 + 缓存摘要，不破坏已有快照。

## 5. 全局货币覆盖

以下金额统一走 `utils/format` → `utils/currency` 单一入口，页面不得自行换算：
球员身价、估值、转会费、俱乐部预算、报价、工资、租借费、买断费、强制/可选买断、
二次转会分成、出场费用、分期付款、其他附加条款。

- 顶栏新增全局选择器；设置页原有货币区保留；
- 应用启动 `hydrateCurrencyFromBackend()` 同步后端汇率与偏好；
- 转会列表展示"原币金额 ≈ 显示金额"，悬停给出汇率/日期/来源；
- 切换币种不重新导入、不重新学习、不改变数据库金额。

## 6. 转会数据完整性报告

新增 `app/services/transfer_integrity.py` 与 `/api/v1/transfer-integrity/*`：

- 同一存档 `source_record_id` 唯一；重复导入幂等（测试：第二次 `imported=0, duplicates=1`）；
- 同日多笔不同球员交易保留为独立记录；
- "相似但 source_record_id 不同"的记录只报告、不合并；
- 跨存档相同 `source_record_id` 允许存在且严格隔离（测试覆盖）；
- 待生效/未完成交易单独统计，**不进入成交价格与归一化**；
- 不完整记录（缺少币种）被显式拒绝并给出错误码 `missing_currency`；
- 审计输出重复、相似、同日多笔、缺金额、未知币种等清单。

## 7. 条款覆盖报告

`/api/v1/transfer-integrity/clauses` 按任务书 17 类条款逐项返回：

`READ_COMPLETE / CONFIRMED_NONE / TERMS_INACCESSIBLE / TERMS_PARTIAL / TERMS_UNKNOWN`。

当前事实：

- 基础转会费、租借费、工资承担、分期、强制/可选买断、出场/国家队/进球/助攻奖金、
  二次转会分成、其他附加条款：有对应数据字段，按记录状态判定；
- 联赛出场费用、奖杯及成绩奖金、利润分成：**当前数据模型没有独立字段**，
  明确返回 `TERMS_INACCESSIBLE`；
- 没有记录时返回 `TERMS_UNKNOWN`，绝不解释为"没有条款"。

## 8. 实际支付与触发结果

`/api/v1/transfer-integrity/payments`：

- 只有检测到 PR #57 的 `transfer_clause_outcomes` 表或费用组成带有真实支付状态时，
  才返回 `AVAILABLE/PARTIAL`；
- 当前 Main 数据仅能确认费用组成状态，逐条款触发与支付流水**不可读取**，
  返回 `NOT_AVAILABLE` 并说明数据源限制；
- 所有预测值与真实支付字段分离（`predictions_separated=true`），不混用。

## 9. 买方画像 / 卖方画像

- 新模块 `app/services/club_relationships.py`，在既有 buying/selling 统计之外新增：
  交易数量、按币种分组的金额与均值、年龄段、位置、议价行为（提交/接受/拒绝/还价）、
  买断/可选买断次数、首末事件时间；
- `GET /api/v1/transfer-learning/relationships` 返回买方↔卖方关系；
  `GET /api/v1/transfer-learning/clubs/{id}` 增加 `bidirectional` 块（主要伙伴、条款组合）；
- 测试覆盖：买方 1 笔 + 卖方 0 笔、卖方 1 笔 + 买方 0 笔、多币种不直接相加、
  关系样本不足 `INSUFFICIENT_SAMPLE`。

## 10. AI 学习可信度

- 四级：`VERIFIED / PARTIALLY_VERIFIED / UNVERIFIED / PREDICTED`；
- 每条关系/画像记录样本量与观察样本量；样本 < 3 返回 `INSUFFICIENT_SAMPLE`；
- PREDICTED 只计入 `predicted_samples`，观察统计中为 0（测试覆盖）；
- 学习事件金额按交易日期汇率归一化到 EUR，写入 `currency_conversions`，可追溯到原始金额；
- 自动流程：新交易 → 生成事件 → 归一化 → 更新俱乐部画像 → 更新关系 → 保存版本；
  无需用户逐笔确认，重复扫描不重复学习。

## 11. 性能与后台稳定性

- 读取逻辑不跳转游戏页面、不修改存档、不重复读取未变化数据（既有被动同步机制不变）；
- 货币换算使用进程内汇率缓存，按快照 id 隔离；汇率写入后失效；
- 归一化与学习按批次写入，避免逐条提交；
- 货币转换与转会同步解耦：货币 API 只读快照，不触发扫描；
- 大型存档分块解析与中断恢复沿用既有管线，本分支未改变其行为。

## 12. 数据库迁移报告

- 新增 revision `d4e5f6a7b8c9`，只 `CREATE TABLE` + 索引，不修改任何既有表；
- 新表：`currency_rate_snapshots`、`currency_display_preferences`、`save_currency_profiles`、
  `currency_conversions`、`club_transfer_relationships`；
- `downgrade()` 逆序删除新表，不触碰业务数据；
- 自动化测试 `test_v454_migration.py`：SQLite `upgrade head → downgrade -1 → upgrade head`，
  并验证既有 `fm_saves` 数据保留；
- 迁移 head 同步测试已更新为 `d4e5f6a7b8c9`。

## 13. 自动化测试

新增：

| 文件 | 覆盖 |
| --- | --- |
| `test_v454_currency.py` | EUR→USD、USD→CNY、GBP→EUR、历史汇率、未知币种、缺汇率、Decimal 精度、原始金额不变、条款归一化、偏好校验 |
| `test_v454_currency_api.py` | 配置、偏好、按日期换算、在线刷新成功/失败、手动汇率、存档识别三态、覆盖率 |
| `test_v454_transfer_integrity.py` | 幂等、同日多笔、重复 ID、跨存档隔离、待生效、不完整记录、相似记录、条款五态、支付限制 |
| `test_v454_bidirectional_learning.py` | 买卖双方分离、多币种不混加、交易日汇率、可信度分层、条款组合 |
| `test_v454_migration.py` | 迁移升级/回滚/再升级 |

本地结果：40 passed。前端 `npm run build`（vue-tsc + vite）通过；
Playwright 货币用例 2 passed。全量后端 pytest 结果与 CI 结果见第 14 节。

## 14. CI 结果

见本 PR 的 GitHub Actions。要求：Backend、Security、.NET、Frontend、PostgreSQL migrations、
Playwright 全部通过；若有真实失败，在分支上修复后重跑，不通过跳过或降低标准。

## 15. 与 PR #57 的兼容性

- 本分支从 Main `6555a8c` 创建，**开发期间未依赖 PR #57 代码**，未修改 PR #57 分支或其 CI；
- 开发过程中 PR #57 已合并到 Main（`a99718d`）。本分支已合并最新 Main 并解决冲突：
  - 唯一文本冲突是两个迁移 roundtrip 测试的 `HEAD_REVISION` 常量（已统一为 `d4e5f6a7b8c9`）；
  - Alembic 由双 head 调整为单链：`c8d9e0f1a2b3 → d3f1a2b4c5e6 (PR #57) → d4e5f6a7b8c9 (本分支)`；
  - `transfer_learning.py` 的 persist 钩子与 PR #57 变更自动合并成功，PR #57 账本测试通过；
  - 适配层现在检测到 PR #57 的 `transfer_clause_outcomes` / `transfer_payment_installments` /
    `transfer_ledger_runs` 表，支付结果接口在结果表为空时返回 `EMPTY`，不伪造数据；
- 合并后本地验证：新增 44 项测试（含两个迁移 roundtrip）通过，PR #57 账本/被动同步与
  `test_api.py` 通过，前端 `npm run build` 通过；
- 新增 `app/services/transfer_ledger_adapter.py`：运行时检测 `Transfer` 是否出现
  `player_uid / from_club_uid / to_club_uid / verification_status / terms_status /
  learning_eligible` 列，以及 `transfer_clause_outcomes / transfer_payment_installments`
  表；存在则自动读取，不存在则用既有 `transfer_history` 作为事实来源；
- 不复制 PR #57 的 `transfer_man` 账本，也不覆盖其 `_source_id`；PR #57 的 `_source_id`
  以 `player_uid + buyer + seller + date + fee_raw + kind` 为指纹，本分支的去重审计
  以 `source_record_id` 为唯一依据，合并后可直接复用；
- 预期合并冲突点：`transfer_learning.py` 的 persist 流程（本分支在事件持久化后插入
  归一化与关系更新）。PR #57 合并后需按最新 Main 变基，保留两侧逻辑；
- Alembic：PR #57 若新增迁移会产生第二个 head，合并时必须创建 merge revision。

## 16. 未完成与限制

1. 无真实 FM27 存档随仓库提供，真实存档币种识别只能由用户在本地通过 API 触发；
2. 联赛出场费用、奖杯/成绩奖金、利润分成在现有数据模型中没有独立字段，
   状态为 `TERMS_INACCESSIBLE`，需要后续数据源接入；
3. 逐条款触发与实际支付流水当前不可读取，只能报告费用组成状态；
4. 免费汇率源只提供最新汇率，历史汇率依赖应用按日累积快照；首次使用历史交易时
   可能无历史快照而保持未换算（这是有意的正确行为）；
5. PR #57 合并后需要一次变基与迁移 head 合并，本报告不作为已合并声明。

## 17. 验收结论

- A 货币识别/保存/换算/显示：通过（40 项测试，前端构建与 e2e 通过）；
- B 转会记录可靠保存：通过（幂等、隔离、状态分层测试）；
- C 条款按真实可读数据解析：通过（五态模型，不可读字段显式声明）；
- D 买卖双方分别学习：通过；
- E 真实/未验证/预测隔离：通过（PREDICTED 不进入观察统计）；
- F 后台同步不影响游戏：沿用既有被动读取，未新增游戏侧操作；
- G CI 完整验证：见 PR 状态；
- H 不影响 PR #57：未触碰其分支与 CI，适配层设计已就绪。
