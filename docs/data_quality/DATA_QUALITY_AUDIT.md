# ScoutMind FM27 V6.5 数据质量与球员数据闭环审计报告

- 审计日期：2026-12-07
- 审计对象：仓库 `scoutmind-fm27`，活动存档 `hu kun-布莱顿`（`fm_saves.id=3`）
- 真实数据库：`%APPDATA%\ScoutMind FM27\data\scoutmind.db`（SQLite，约 2.95 GB）
- 审计方式：只读 SQL + 代码静态审计；未修改数据库、未修改游戏存档
- 结论口径：`PASS` / `PARTIAL` / `FAIL` / `NOT_RUN` / `BLOCKED`

> 本报告先于任何修改产出。所有数字来自真实库的一次性只读查询，不使用 Mock/Fixture 冒充存档数据。

---

## 1. 执行摘要

| 问题 | 真实状态 | 结论 |
| --- | --- | --- |
| CA/PA 是否缺失 | 48,350 / 48,350 有值，0 条越界，0 条 CA>PA | 覆盖 100%，但只有范围/关系校验，没有第二来源交叉验证 → `PARTIAL` |
| 身价缺失 | 39,285 / 48,350 有值，缺失 9,065 | 覆盖率 81.25%，缺失保持 NULL → `PARTIAL` |
| 合同到期 | 41,630 / 48,350 有值，缺失 6,720 | 覆盖率 86.10%；分字段合同明细 0 条 → `PARTIAL` |
| 俱乐部归属 | 43,072 / 48,350 已解析，5,278 未解析、0 条悬空外键 | 覆盖率 89.08% → `PARTIAL` |
| 历史快照 | 48,350 条，1 个 `game_date`（2026-07-31） | 快照覆盖 100%，但多日期历史 0 人 → 成长分析不可用是**数据不足**而不是零成长 |
| 成长分析 | 活动存档 0 名球员满足 ≥2 个 `game_date` | `NOT_RUN`（历史观察不足）；旧存档 `id=1` 有 4 个日期、54,622 人可分析 |
| 比赛统计 | `player_statistics` 0 行，快照统计列全 NULL | 数据源/适配器未提供 → `BLOCKED`，不得填 0 |
| 转会记录 | 16,580 条（completed 16,469 / pending 77 / agreed 34） | 记录存在；13,620 条 completed 费用未知保持 NULL → `PARTIAL` |
| 统计分母 48,350 vs 50,483 | 两个不同业务口径 | **面板混用分母**，已定位并修复 |

---

## 2. 基线

- 仓库当前分支：`release/v6.5.0`；`origin/main` = `040c57218eab1bbd5e1924509ffd2e95a0d4d295`。
- 活动存档：`id=3`，`hu kun-布莱顿`，`game_build=26797085`，`game_version=FM27`。
- 当前来源：`fmsuperscout`（FMSuperScout 导出，经适配层转换），最近导入 `import_jobs.id=10`。
- 运行时 Live Reader 对 build 26797085 返回 `Unsupported`，运行时内存读取保持关闭；静态存档/导出读取可用。
- 旧存档：`id=1`（同名“我的 FM27 存档”，非活动），476,068 条快照、4 个 `game_date`、75,137 个实例。
- 迁移链 head：`g3c4d5e6f7a8`。

---

## 3. 数据质量面板与链路映射

### 3.1 后端 API

| API | 实现 | 用途 |
| --- | --- | --- |
| `GET /api/v1/meta/bootstrap` | `backend/app/api/routes_core.py` | `capabilities.statistics` 按 `player_statistics` 行数判断 |
| `GET /api/v1/saves/{save_id}/summary` | `backend/app/api/routes_core.py` | `coverage.players/snapshots/transfers/clubs` |
| `GET /api/v1/data-quality/trust` | `backend/app/analytics/trust.py` | 全局可信度 7 状态与覆盖率 |
| `GET /api/v1/data-quality/trust-v2` | `backend/app/services/data_trust.py` | 8 状态映射与修复入口 |
| `GET /api/v1/data-quality/report` | `backend/app/quality/rules.py` | 缺失、负值、同日重复/冲突、来源等规则 |
| `GET /api/v1/data-quality/history-pipeline` | `backend/app/analytics/history_pipeline.py` | 原始快照 → canonical → 可分析球员逐层排除原因 |
| `GET /api/v1/data-quality/governance/overview` | `backend/app/quality/review.py` | Canonical 审核队列与治理总览 |

### 3.2 真实读取入口

| 入口 | 说明 |
| --- | --- |
| `POST /api/v1/imports/fmscout` | 当前活动存档的真实入口：FMSuperScout 导出 → 适配器 → `ScanImporter` |
| `POST /api/v1/imports/scan` | 通用扫描协议入口（Live Reader / 手工 payload） |
| `backend/app/ingestion/adapters/fmscout.py` | 字段映射、来源标记、统计能力声明 |
| `backend/app/ingestion/importer.py` | 球员身份、快照、属性、俱乐部、转会、统计写入 |
| `desktop-shell` + Reader | 运行时内存读取；build 26797085 当前返回 Unsupported |

### 3.3 前端组件

| 页面/组件 | 位置 | 现状 |
| --- | --- | --- |
| 数据与诊断 · 数据覆盖度 | `frontend/src/views/DataView.vue` | 显示 `coverage.players`（50,483）与导入历史 `player_count`（48,350），**未解释差异** |
| 数据治理中心 · 数据可信度 | `frontend/src/views/GovernanceView.vue` | 7 状态表格；历史快照与成长显示为 0/不足，但未区分“无快照”和“只有一个日期” |
| 球员发展 | `frontend/src/views/DevelopmentView.vue` | 依赖 `development_board`，活动存档无 ≥2 日期球员 |
| 表现分析 | `frontend/src/views/PerformanceView.vue` | 依赖 `player_statistics`，当前为空 |
| 转会 | `frontend/src/views/TransfersView.vue` | 读取 `transfer_history`，未知费用保持空 |

---

## 4. 分母对账：48,350 与 50,483

### 4.1 实测

| 指标 | 数值 | 来源 |
| --- | --- | --- |
| `player_instances`（活动存档） | **50,483** | `SELECT count(*) FROM player_instances WHERE fm_save_id=3` |
| 有至少一条快照的实例 | **48,350** | `player_instances.latest_snapshot_id IS NOT NULL` |
| 无快照实例 | **2,133** | 50,483 − 48,350 |
| 最近导入 `import_jobs.player_count` | **48,350** | `import_jobs.id=10` |
| 快照总数 | **48,350** | `player_snapshots`（每实例 1 条） |
| 无快照实例中被 `transfer_history` 引用 | **2,133 / 2,133** | 全部是转会账本建立的球员身份骨架 |
| 无快照实例创建时间 | 2026-12-06 10:32:20 ～ 10:32:25 | 转会历史导入阶段批量创建 |
| 有快照实例创建时间 | 2026-12-07 12:37:25 ～ 12:41:16 | 球员扫描导入 |

### 4.2 结论

- **48,350 = 有真实球员快照的球员数**，也是最近一次扫描导入的 `player_count`。
- **50,483 = 当前存档的全部球员身份实例**，其中 2,133 人只被转会历史引用，从未被球员扫描读取过详细字段。
- 两者不是“正确/错误”，而是**两个业务范围**。面板必须在同一处同时展示：
  - 身份档案总数（50,483）
  - 有快照球员（48,350）
  - 仅转会引用球员（2,133）
- 现有 `save_summary.coverage.players` 返回 50,483，而导入历史显示 48,350，前端没有解释 → 用户看到“数字对不上”。

### 4.3 UID 唯一性

| 指标 | 数值 |
| --- | --- |
| 不同 `save_local_uid` | 49,181 |
| 重复 UID 组 | 1,302 |
| 重复 UID 多出的实例 | 1,302 |
| 重复组涉及的身份行 | 2,604（1,302 组 × 2） |
| 同一 UID + 同一 `uid_occurrence` 的重复 | 0 |
| 同一 UID 但不同 `player_id` 的组 | **1,302 / 1,302** |

结论：`(fm_save_id, save_local_uid, uid_occurrence)` 唯一约束有效，没有同作用域重复行；但 1,302 个 UID 被两个不同球员复用（`uid_occurrence=0/1`），属于**UID 复用/冲突**，必须单独报告，不能当成同一球员合并，也不能当作两个正常独立球员静默计入。

---

## 5. 字段级实测（活动存档，最新快照 48,350 人）

| 字段 | 有值 | 覆盖率 | 格式/范围有效 | 说明 |
| --- | ---: | ---: | ---: | --- |
| CA | 48,350 | 100.00% | 48,350（1–200） | 0 条越界；0 条 CA=0 |
| PA | 48,350 | 100.00% | 48,350（1–200） | 0 条越界；0 条 PA=0 |
| CA ≤ PA | — | — | 48,350 | 0 条 CA>PA |
| 年龄 | 48,350 | 100.00% | 48,350 | 由 `game_date` 推导或来源提供 |
| 位置 | 48,350 | 100.00% | 48,350 | 位置映射存在 |
| 属性 | 48,350 | 100.00% | 2,127,400 个属性值 | 每名球员约 44 项 |
| 身价 | 39,285 | 81.25% | 39,285（≥0） | 缺失 9,065，保持 NULL |
| 工资 | 41,626 | 86.09% | 41,626（≥0） | 缺失 6,724 |
| 合同到期 | 41,630 | 86.10% | 41,630 | 缺失 6,720 |
| 合同分字段明细 | 0 | 0.00% | 0 | `contract_fields_json` 全 NULL，来源未提供 |
| 俱乐部 ID | 43,072 | 89.08% | 43,072 | 缺失 5,278；非空值 100% 能解析到同存档俱乐部 |
| 游戏日期 | 48,350 | 100.00% | 48,350 | `game_date_status=verified`，来源 `protocol_game_date` |
| 出场/首发/时间/进球/助攻/牌/评分 | 0 | 0.00% | 0 | 适配器与读取器未提供 |

### 5.1 CA/PA 真实性

- 已做：协议类型校验、1–200 范围校验、`CA ≤ PA` 关系校验、来源与 `game_date` 可追溯、`game_build` 记录。
- 未做：与游戏内页面或第二个独立来源逐项交叉比对；当前没有第二份独立观测。
- 因此只能标记为 **来源已确认（source_confirmed）+ 结构有效**，不能标记为“真实性已验证（cross_checked）”。
- 1,302 个 UID 冲突组中的 CA/PA 仍然逐条有效，但球员身份归属需要人工确认，不能用于需要唯一身份的榜单。

### 5.2 身价与合同

- 身价：39,285 条有效，9,065 条 NULL；没有 0 值冒充未知，没有负值。
- 合同：`contract_end` 41,630 条；`contract_fields_json` 0 条，说明工资结构、违约金、续约选项等**明细未读取**。
- 合同到期日有效范围：2026-08-26 ～ 2034-06-30。
- 不得把身价当转会费：二者来自不同表/字段（`player_snapshots.market_value` vs `transfer_history.base_fee`），当前代码未混用。

### 5.3 俱乐部归属

- 俱乐部目录 5,224 家（活动存档），用户俱乐部 1 家。
- 球员俱乐部链接 43,072 条，0 条指向不存在或跨存档的俱乐部。
- 5,278 名球员 `club_id=NULL`：不能当作“自由球员”，应标记 `MISSING`/`UNKNOWN`。
- `squad_assignments` 40,527 行、`loan_records` 2,801 行，可用于区分一线队/预备队/青年队/外租。
  - 一线队 31,627、青年队 8,613、预备队 287；
  - 外租 `loaned_in` 2,801（与梯队可重叠）；
  - 无阵容声明 7,823 人（48,350 − 40,527）。
- 5,278 名未解析俱乐部的球员不得显示为自由球员或已离队；当前没有“已离队/自由球员”的独立证据字段。

---

## 6. 历史快照与成长分析

| 指标 | 活动存档 id=3 | 旧存档 id=1 |
| --- | ---: | ---: |
| 快照总数 | 48,350 | 476,068 |
| 不同 `game_date` | **1**（2026-07-31） | 4（2026-12-06 ～ 2028-08-05） |
| 每实例快照数 >1 | 0 | 大量（单日 285,330 条 > 75,137 实例） |
| ≥2 个 `game_date` 的球员 | **0** | **54,622** |
| `player_observation_canonicals` | 0 | 0 |
| `player_uid_observations` | 0 | 0 |

结论：

1. 活动存档的“历史快照 0%”实际是“**只有 1 个游戏日期**”，不是快照没保存；48,350 条快照已经落库。
2. 成长分析要求至少两个不同 `game_date`，因此活动存档返回“历史观察不足”是正确行为，不能生成虚假成长榜。
3. 成长引擎已有 legacy 回退：没有 canonical 行时使用原始快照，并按**不同 `game_date`** 折叠同日重复扫描（`backend/app/analytics/development.py`）。
4. 旧存档 `id=1` 证明成长引擎具备可运行样本（54,622 人），但它是非活动存档，不能替代活动存档验收。
5. `player_observation_canonicals` 与 `player_uid_observations` 均未由导入流程填充，导致治理页显示 0 组；这是**治理表未生成**，不是没有原始快照。

---

## 7. 比赛统计

| 项目 | 状态 |
| --- | --- |
| 协议模型 `SeasonStatisticsRecord` | 存在（`backend/app/ingestion/protocol.py`） |
| 数据库表 `player_statistics` | 存在，0 行 |
| 快照内 `appearances/minutes_played/goals/assists` | 48,350 条全部 NULL |
| FMSuperScout 适配器 | 硬编码 `statistics: False` 且 `statistics: []`（`backend/app/ingestion/adapters/fmscout.py`） |
| 导入覆盖率计算 | 检查 `isinstance(row.get("statistics"), dict)`，但协议是 list → **统计覆盖率永远 0.0**（`backend/app/ingestion/importer.py`） |
| 运行时读取器 | build 26797085 `Unsupported`，内存读取关闭 |
| 结论 | **BLOCKED**：当前数据源无法提供出场/首发/时间/进球/助攻/牌/评分；不得填 0 或示例数据 |

需要修复的确定性 bug：导入覆盖率应识别非空 `list`；修复后仍应报告 `statistics=0.0`（因为适配器确实没有数据），而不是错误地“未检查”。

---

## 8. 转会与合同

### 8.1 转会状态

| `status` | 行数 |
| --- | ---: |
| completed | 16,469 |
| pending | 77 |
| agreed | 34 |
| **合计** | **16,580** |

### 8.2 费用与币种

| 指标 | 数值 |
| --- | ---: |
| completed 中 `base_fee` 已知 | 2,849 |
| completed 中 `base_fee` 为 NULL | 13,620 |
| completed 中 `base_fee=0` | 2,498 |
| `transfer_type=free_unverified` 且费用 0 | 2,540 |
| `currency=UNKNOWN` | 16,546 |
| `currency=EUR` | 34（全部为 agreed） |
| `currency_original` 非空 | 0 |
| `learning_eligible=1` | 2,057 |
| `transfer_clauses` | 3,202（FIXED_FEE 2,919、APPEARANCE_FEE 103、INSTALLMENT 55、LOAN_MONTHLY_FEE 36、SELL_ON_PROFIT_PERCENT 33、EXTRA_BONUS 32、INTERNATIONAL_APPEARANCE_FEE 24） |
| `transfer_payment_installments` | 147 |
| `loan_records` | 2,801 |

结论：

1. 未知费用保持 NULL，没有用 0 填充，符合规则。
2. `free_unverified` 的 2,540 条费用为 0，必须保持“未验证免费”语义，不能升级为已验证 FREE。
3. 34 条 agreed 记录 `currency=EUR` 但 `currency_original` 为空，属于**潜在币种推断**，需要人工复核，不能静默当作已验证。
4. 条款表存在完整语义（固定费用、出场费、分期、租借月费、转售分成），但 13,298 条 `terms_status=UNKNOWN`，说明大部分历史记录没有可解析条款块。
5. `verification_status` 分布：VERIFIED 2,057、PARTIALLY_VERIFIED 14,489、UNVERIFIED 34（与学习资格数量吻合）。
6. `transfer_type` 分布：UNKNOWN 13,297、free_unverified 2,540、permanent 452、loan 291、LOAN 1；类型未知不等于免费或永久转会。

### 8.3 合同

- 到期日 41,630 条；明细 0 条。
- `contract_end` 缺失的 6,720 人不能进入到期风险排序。
- 没有“合同已确认无”与“尚未读取”的区分字段；应在质量面板按 `MISSING`（来源给了空）与 `NOT_READ`（来源没有该块）分别报告。

---

## 9. 根因（按优先级）

### P0

1. **分母混用**：`save_summary.coverage.players` 用实例数（50,483），导入历史用快照数（48,350），前端无解释。
2. **快照历史与成长被同一个 0 表达**：只有 1 个 `game_date` 时，面板同时显示“历史 0% / 成长不可用”，用户无法区分“没保存快照”与“只观察了一天”。
3. **比赛统计不可读但被显示为 0**：适配器硬编码无统计，导入覆盖率计算又有 list/dict bug。
4. **CA/PA 真实性只有结构校验**：没有“来源确认”与“交叉验证”的分离，容易被误读为已完全验证。

### P1

5. 2,133 名“仅转会引用球员”被计入球员总数，拉低所有字段覆盖率。
6. 1,302 个 UID 冲突组没有独立报告。
7. 合同明细 0 条、13,298 条转会条款状态 UNKNOWN，面板没有区分“未读取”与“确认无”。
8. `player_uid_observations` 与 canonical 表未生成，治理页 0 组。

### 非问题（保持现状）

- 未知费用 NULL、未知金额不设为 0：已正确。
- 快照 append-only：已由 `uq_snapshot_instance_time` 与导入逻辑保证。
- 游戏日期不使用系统日期：`game_date_status=verified` 48,350/48,350。
- 存档隔离：所有查询按 `fm_save_id` 过滤。

---

## 10. 修复计划（对应任务阶段）

| 阶段 | 动作 | 验收 |
| --- | --- | --- |
| 二 | 新增字段级质量服务：7 状态、覆盖率/格式有效率/来源验证率/AI 可用率四率分离 | 单元测试 + 真实存档 API 数值 |
| 三 | 分母拆分为身份实例/有快照/仅转会引用；UID 冲突单列 | 50,483 / 48,350 / 2,133 / 1,302 与实际一致 |
| 四 | 俱乐部归属按已有 `squad_assignments`/`loan_records` 输出归属类型；无法判定保持 UNKNOWN | 覆盖率与失败原因可查 |
| 五 | 同存档 + 同球员 + 同 `game_date` 的重复扫描保留原始快照，但只产生一个观测点（canonical/成长按 distinct `game_date` 折叠），不覆盖历史 | 新测试：同日重扫不新增日期、不同日新增日期 |
| 六 | 成长分析继续要求 ≥2 个不同 `game_date`；不足时明确返回“历史观察不足” | 活动存档 0 人、旧存档 54,622 人 |
| 七 | 修复统计覆盖率 list/dict bug；比赛统计统一标记 `NOT_READ` + 阻塞原因 | 面板不再显示 0% 已检查 |
| 八 | 转会/合同质量分层：已读取/部分/无记录/未读取/失败；未知金额保持 NULL | 真实库计数核对 |
| 九 | AI 资格按字段输出：无来源 CA/PA、未解析俱乐部、不完整统计、未验证费用不可用 | 单元测试 + API |
| 十 | 前端五层面板：基础/球队/历史/比赛/转会合同；每项显示四率、来源、时间、失败原因 | 页面构建 + 真实 API |
| 十一 | 真实存档验收与自动化测试分开标注 | 见后续验收文档 |

---

## 11. 验收边界（本次必须先说清）

- **可以通过真实存档验证**：球员字段覆盖、俱乐部归属、UID 冲突、转会状态与费用 NULL、合同到期覆盖、单日期快照保存与同日幂等。
- **只能通过自动化测试验证**：同日重扫幂等、不同日新增、保存失败/重启恢复逻辑、AI 资格规则。
- **受 FM27 数据源限制**：比赛统计（适配器/读取器不提供）、合同分字段明细、历史条款解析、跨多日真实成长（需要用户继续游戏并再次扫描）。
- **不得声称 PASS**：实时游戏内新交易捕获、游戏重启自动恢复、多日期成长在活动存档上的结果。

---

## 12. 审计结论

数据并非“大面积缺失”，真正的问题是：

1. 统计口径混用与状态语义不完整；
2. 快照、历史、成长三种不同状态被同一个 0 表达；
3. 比赛统计在数据源层不可用，但面板没有明确标记 `NOT_READ`；
4. CA/PA 只有结构校验，缺少“来源确认 vs 交叉验证”的区分；
5. 1,302 个 UID 冲突与 2,133 名仅转会引用球员没有单独暴露。

后续修改将以“真实口径、状态可解释、未知不填 0、AI 按字段授权”为准，不以覆盖率达到 100% 为目标。

## 13. 审计后已实施

| 实施项 | 位置 |
| --- | --- |
| 五层字段质量 API（7 状态、四率、AI 资格） | `backend/app/services/data_quality.py`，`GET /api/v1/data-quality/fields` |
| 身份档案 / 有快照 / 仅转会引用分母拆分 | `backend/app/api/routes_core.py` `save_summary` |
| 信托分母与说明修正 | `backend/app/analytics/trust.py` |
| 比赛统计覆盖率 `list/dict` bug 修复 | `backend/app/ingestion/importer.py` `_coverage` |
| 成长时间线同日折叠与按日期排序 | `backend/app/analytics/development.py` `growth_profile` |
| 前端五层面板与分母标签 | `frontend/src/views/GovernanceView.vue`、`DataView.vue` |
| 自动化测试 | `backend/tests/test_v65_data_quality.py`（8 项） |

验收结果与仍受数据源限制的项目见 `PLAYER_SNAPSHOT_ACCEPTANCE.md`、`MATCH_STATS_SOURCE_AUDIT.md`、`PLAYER_DATA_TRUST_REPORT.md`。
