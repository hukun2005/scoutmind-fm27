# Changelog

本文件记录 ScoutMind 的重要变更。编号对应 `docs/evidence/` 下的验收证据。

## [V6.6.16] - 2026-12-10

### 变更

- **取消历史转会条款 AI 学习**：停止 `TransferClauseLearningEngine` 自动调度、
  条款偏好评估（`clause_preferences`）、俱乐部条款偏好/条款组合画像，以及交易策略中的
  分期、附加奖金、二转分成、租借买断偏好归纳。历史 `transfer_clauses` 数据完整保留，
  仅用于只读查询与审计。
- **转为规则化条款建议**：`proposal_optimizer` 改为确定性规则模板，依据身价、真实成交
  参考、合同剩余、预算/工资预算与谈判目标生成五种结构与三档方案；响应明确标记
  `recommendation_basis=RULE_BASED_TEMPLATE`、`historical_clause_learning=DISABLED`、
  `confidence_source=RULE_BASED`，未知金额仍为 `NULL`。
- **API**：`POST /market/learning/evaluate` 不再返回条款偏好评估（`clause_preferences=null`
  且 `clause_learning=DISABLED`）；`/market/clauses*` 继续作为只读原始数据接口。
- **前端**：市场学习面板将条款计数标注为原始记录；移除转会总监页的「条款样本」展示。
- **测试**：新增 `test_v66_clause_learning_disabled.py`，覆盖条款学习关闭、规则方案生成、
  预算/身价/币种/未知金额边界，以及交易行为、价格与俱乐部策略学习回归。

## [V6.6.15] - 2026-12-09

### 修复

- **转会候选列表 500 修复**：`big_five_case` 无条件访问 `from_club_name/to_club_name`，
  而 `TransferCandidate` 只有俱乐部 ID，导致 `/transfers/candidates` 抛 `AttributeError`；
  改为仅当模型存在名称列时才追加名称条件。
- **迁移往返用例同步新 head**：`test_v332_07/08` 的 `HEAD_REVISION` 更新为 `i5e6f7a8b9c0`。

## [V6.6.14] - 2026-12-08

### 改进

- **转会列表按球员姓名搜索**：`GET /transfers` 新增 `search`，转会页新增球员搜索框（回车/清空触发）。
- **成交明细展开补充证据**：展开行增加记录 ID、赛季、合同剩余月、成交时 CA 等可核对字段。

## [V6.6.13] - 2026-12-08

### 改进

- **转会数据来源透明化**：`GET /transfers` 返回 `sources`（按来源的真实转会/已隔离注册
  变更计数），转会页在覆盖率旁边显示「真实转会 N 笔 · 注册变更（已隔离）M 笔」。
- **真实存档验收记录**：新增 `docs/v6/REAL_SAVE_VERIFICATION_2026-12-08.md`，
  记录阿森纳 2026/27 转入 12/转出 17 与当前读取结果（2/0）的差异及原因（读取器未覆盖
  游戏转会历史表）。

## [V6.6.12] - 2026-12-08

### 变更

- **存档起始边界持久化**：`fm_saves` 新增 `start_game_date` / `start_season`
  （Alembic `i5e6f7a8b9c0`），由存档内最早可信快照日期写入；学习状态与市场基线优先使用它。
- **删除历史反向构造交易模块**：移除无调用方的 `services/registration_history.py`
  及其测试；注册变更不再由球员历史俱乐部记录生成。
- **历史样本隔离审计**：市场学习状态新增 `isolated_samples`，记录被隔离的注册变更
  数量、来源与原因（不参与学习与统计，原始证据保留）。

## [V6.6.11] - 2026-12-08

### 改进

- **存档起始边界进入学习链路**：以存档内最早可信快照日期作为 `start_date`，
  市场学习只统计该日期之后、当前赛季真实发生的转会（`min_date` + `strict_season`）。
- **不再扫描/回填开档前历史窗口**：初始化时跳过在存档起始日之前结束的夏窗/冬窗，
  不生成历史学习批次；`fm27_club_join` 注册变更不进入学习样本。
- **自由签约类型**：自由球员签约显示「自由签约」/「自由签约（未确认费用）」，
  不再显示为 UNKNOWN。

## [V6.6.10] - 2026-12-08

### 改进

- **转会记录默认排除“注册变更”**：`fm27_club_join` 是快照对比得到的加盟事件
  （没有费用/类型，日期是加盟日期，所以会出现 2026-02-02 这类早于赛季的日期），
  不再混入转会列表、统计和学习样本；转会页新增「包含注册变更（非转会）」开关。
- **AI 学习只使用当前赛季的真实转会**：学习样本排除注册变更，并取消“回退到历史
  赛季/跨存档”的扩大范围逻辑（`strict_season`）；新开档不再依赖上一个夏窗/冬窗，
  之后新发生的真实转会继续进入学习。

## [V6.6.9] - 2026-12-08

### 改进

- **AI 学习来源标注到赛季**：市场学习状态新增 `data_source`，按当前存档日期得出赛季
  （例如 2026/27）；没有可信游戏日期时回退到最近有数据的赛季并明确说明。
  面板显示「数据来源：2026/27 赛季」，市场基线与学习本就按该赛季取数。
- **只给 API Key 就自动配置**：AI 模型卡片改为「服务商 + API Key」，内置
  DeepSeek / OpenAI / Kimi / 通义千问预设，地址与模型名自动填好；只有选「自定义」
  才需要手填地址与模型名。

## [V6.6.8] - 2026-12-08

### 改进

- **转会类型不再显示英文 UNKNOWN**：接口返回的类型统一按小写匹配；来自快照对比
  （`fm27_club_join`）的俱乐部变更显示「俱乐部变更」，其它未知类型显示「类型未知」。
- **AI 配置入口更明显**：系统设置页右上角新增「配置 AI Key」按钮，点击滚动到
  「AI 模型（可选）」卡片；AI 助手页横幅按钮改为实心「配置 AI Key」，跳转后自动定位。

## [V6.6.7] - 2026-12-08

### 改进

- **俱乐部概览五大联赛优先**：在“机会数、球员数”排序之前增加五大联赛优先级
  （英超/西甲/意甲/德甲/法甲），名单里给这些俱乐部显示「五大联赛」标签；
  与转会记录的判定共用 `league_tiers`。

## [V6.6.6] - 2026-12-08

### 改进

- **俱乐部概览不再被空俱乐部淹没**：默认只显示“有球员或有转会机会”的俱乐部，
  并按机会数、球员数排序；新增「只看有球员」「只看有機會」「显示空俱乐部」三个开关，
  查询回到第一页。真实存档：39,118 家俱乐部收敛为 4,261 家，接口耗时约 0.5 秒。

## [V6.6.5] - 2026-12-08

### 新增

- **客户自带 AI API**：系统设置新增「AI 模型（可选）」，填写 Base URL、模型名与
  API Key 后保存到本机 `data/ai_config.json` 并立即生效；提供「测试连接」与
  「清除 Key」。AI 助手页未配置提示旁新增「添加 API」按钮，直达设置页。
  Key 只保存在本机，状态接口只返回掩码。
- AI 能力标记改为同时要求“已启用 + 已配置 Key”，避免只开开关却无法调用。

## [V6.6.4] - 2026-12-08

### 新增

- **转会记录 / 转会动态五大联赛优先**：转会列表、转会事件、转会候选在原有排序之前
  增加“涉及英超、西甲、意甲、德甲、法甲俱乐部”的优先级，其余记录保持原来的
  日期/金额顺序；转会记录新增 `big_five` 标记，列表里显示「五大联赛」标签。
  判定依据俱乐部联赛（爆棚中文译名，兼容英文安装），并按存档收窄，避免同名俱乐部
  的跨存档脏数据造成误判。

## [V6.6.3] - 2026-12-08

### 新增

- **全站球员中文名**：新增响应层中间件，凡 JSON 里带 `player_name` / `full_name`
  且没有 `name_zh` 的对象，自动用游戏语言库索引补 `name_zh`（原字段不变）；
  转会总监机会雷达、转会记录、球探、治理队列、首页转会表、球员详情的转会记录等
  统一改用中文名显示（无译名时保持英文）。
- **招募推荐「为什么」抽屉**：候选列表每行新增「为什么」按钮，逐项展示推荐等级、
  综合评分、数据覆盖率、六个维度的权重/得分/依据/缺失字段、强项与风险、评分缺口
  与评级规则；全部来自同一次搜索响应，AI 不参与打分。

### 说明

- 中文名来自玩家安装目录的 `lang_db.dat`（见 V6.6.2），无可靠译名时保留英文原名，
  不做机器翻译。

## [V6.6.2] - 2026-12-08

### 新增

- **语言库姓名索引（中文名称补丁）**：爆棚补丁把 `2700_fm/lang_db.dat` 整体替换为
  中文姓名对照表，旧实现把 `.dat` 当作无结构二进制跳过，球员中文名只能来自仓库
  内置词典（约 38%）。现在启动时后台只读解析该文件，按 SHA-256 缓存为姓名索引，
  并与内置词典合并（`shared/first/last` 以玩家目录为准，`exact` 仍是游戏渲染缓存）。
  真实补丁：315k 个词条、295k 个可确定译名，首次构建 4.7 秒、命中缓存 0.2 秒；
  在线存档去重姓名覆盖率 66,064 / 78,942 = 83.7%，`Harry Kane → 哈里·凯恩`。
  手动「扫描中文名称补丁」时同步刷新索引，扫描结果新增 `lang_db` 状态。
- 姓名解析支持单名球员（`Hulk`）与多词姓氏（`de Jong`、`van Dijk`）。

## [V6.6.1] - 2026-12-08

### 修复

- **数据健康页 HTTP 500**：真实存档 4 有 34,869 家俱乐部，旧实现把全部俱乐部 ID 作为 `IN`
  参数，超过 SQLite 32,766 个变量上限，抛出 `too many SQL variables`。数据健康、诊断与
  安全修复改为 `EXISTS` 子查询，参数数量不再随俱乐部数量增长。
  新增 40,000 家俱乐部的回归测试，并在真实存档副本上验证三个接口均正常返回。

## [V6.6.0] - 2026-12-08

本队阵容识别、自由球员判定、货币换算、中文名称补丁与存档安全删除修复。

### 修复

- **本队阵容（P0）**：存档切换现在写回后端（`POST /saves/{id}/activate`），同一用户只保留一条
  `is_active`；导入按扫描报文 `myClub` 绑定本队，并提供 `POST /saves/{id}/reconcile-user-club`
  按最近报文修复换队后仍指向旧球队的问题。真实存档验证：阿森纳一线队 25 人正确显示。
- **自由球员（P0）**：`club_id` 为空不再直接判为自由球员；有工资或合同证据时保持 `unknown`。
  真实存档：9,223 名无俱乐部球员中 115 名有合同证据，不再误标自由身。
- **货币（P0）**：前端支持任意已支持币种的交叉换算（GBP→CNY/EUR），原始金额与币种永不改写；
  导入用扫描报文 `base_currency` 补齐 `UNKNOWN` 币种并保留 `currency_original`。
  真实存档回填 2,948 笔，金额零改动。
- **存档删除（P1）**：新增删除预览与 `DELETE /saves/{id}`；当前存档、运行中导入、删除失败回滚均受保护，
  只清理应用内部数据与扫描副本，不触碰 FM27 原始文件与爆棚补丁。

### 新增

- **爆棚中文名称同步（P1）**：自动检测 Steam/自定义安装目录与数据库版本，增量扫描 LNC/EDT/TXT
  （SHA-256 缓存），按俱乐部 UID 精确写入 `clubs.name_zh`，保留英文原名；二进制 DBC/DAT
  记录哈希与失败原因，不按文本误读。真实补丁解析出 7,594 个俱乐部中文名。
- 设置页「游戏数据 · 中文名称同步」：安装目录、版本、补丁状态、扫描时间、名称数量、
  失败文件与导出扫描报告。

## [V6.5.0] - 2026-12-07

FM27 历史转会费用与合同条款取证专项 + 永久原始交易账本。

### 新增

- **滚动窗口逐笔转会费**：解析 `transfer_man` 行内 `fee` 原值；布莱顿 351 笔、埃弗顿 1,203 笔
  真实费用，俱乐部→俱乐部覆盖率 91.88% / 58.28%。
- **费用真实性交叉验证**：交易日与球员 `club_join_date` 一致率 100% / 98.22%；
  费用/身价比值中位数 0.31 / 0.35。
- **合同条款**：出场费、国家队出场费、分期、二转利润分成、租借月费；
  未校准条款（`EXTRA_BONUS`、买断）保留原值并标 `UNVERIFIED`。
- **永久原始交易账本**：`raw_transfer_observations` 追加式快照，状态变化不覆盖旧证据；
  未完成报价/谈判/取消/拒绝也进入账本。
- **未知费用保护**：`fee_state` 区分 KNOWN / UNRECORDED / UNKNOWN / NOT_APPLICABLE；
  `FREE_UNVERIFIED` 不再写 0，未知金额一律 NULL。
- **采集健康**：本轮新增、累计保存、无 ID 隔离、解析失败、监控状态。

### 限制

- 已被 FM27 清理的旧窗口逐笔费用无法恢复（`BLOCKED_BY_SOURCE`）。
- `news` 分区完整扫描后仍无可读金额文本。
- 运行时内存读取未取得验证布局，保持关闭。
- 游戏内新发生交易的实时捕获、游戏重启恢复尚未完成真实验收。
- 存档未声明基础货币代码时，金额只保留原值，不推断币种。

## [V4.5.7] - 2026-12-03

发布收口：货币切换全局同步、转会覆盖率逐层解释、50 万行审计内存修复、安装包与验收文档。

### 新增

- **全局货币同步**：`currency_display_preferences.source`（`default` / `user` /
  `save_detection`）+ 迁移 `e9d8c7b6a5f4`。FM27 游戏内切换货币后自动更新全局显示，
  用户显式选择不被覆盖；只改展示，不改原始金额/币种/历史汇率。
- **逐层转会审计**：`ExtractionResult` 与覆盖率 API 返回非转会行、字段不可读行、
  空槽、未遍历、取消/拒绝/未识别状态、重复来源 ID、缺失球员/买方/卖方、
  可学习记录数；`include_source_layers=true` 可按需只读重解析。
- `fm27_local_check.py` 输出逐层统计与状态分类，并更新为 V4.5.7。

### 修复

- `ledger_coverage.audit_ledger` 改为 SQL 聚合：50 万行不再一次性加载 ORM 对象，
  消除 OOM；10 万行覆盖率审计由 2.63s 降至 0.45s。
- 桌面端与后端版本号统一为 `4.5.7`（此前桌面端残留 `4.3.6`）。

### 验收

- 真实存档：声明 21,608 行 / 入库 11,779 行 / 条款 1,916 条 / 学习事件 10,659 条；
- 真实数据库副本升级：11,779 条无丢失；
- Windows 安装包：`release/ScoutMind-FM27-Setup-x64.exe`（未签名）；
- 详见 `docs/v4.5.7/`。

## [V4.5.0] - 2026-12-02

真实 FM27 存档自动发现、安全快照、fmsave 合同链读取与事件分类。

### 新增

- **存档自动发现**：`services/save_discovery.py` 扫描 Documents / OneDrive / Steam Cloud /
  LocalAppData Cloud / Saved Games / 游戏设置；只读读取大小、mtime、文件头与可选内部元数据。
  多个候选无法唯一确定时 `current=None`，只给出未验证的 `most_likely`。
- **安全快照**：`services/save_snapshot.py` 稳定性检测 + 只读复制 + 复制前后 SHA-256 校验 +
  manifest；不一致副本一律丢弃重试，绝不修改源存档。
- **存档监控**：`services/save_watch.py` 轮询文件变化、稳定后建快照，并按哈希抑制重复复制。
- **合同链事件**：`services/contract_events.py` 将合同链拆为 `CONTRACT_* / LOAN_* /
  PRE_CONTRACT_SIGNED / CLUB_CHANGED / UNKNOWN_EVENT`；合同链**不会**生成任何
  `TRANSFER_*`，金额未知保持 `NULL`，同日多俱乐部交叠一律 `UNKNOWN_EVENT`。
- **持久化与查询**：新增 `save_snapshots` / `contract_events` 表（迁移
  `c5d6e7f8a9b0`）与 `GET /api/v1/contract-history/{events,summary,snapshots}` 只读接口。
- **真实存档验收脚本**：`scripts/fmsave_real_save_probe.py`（fmsave 0.17.0 可选依赖，
  见 `backend/requirements-fmsave.txt`）。

### 真实验收（本机，2026-12-02）

FM27 `27.1.0+2505117`，游戏日期 `2027-08-24`；安全快照 SHA-256 前后一致；fmsave 37 个
reader 全部 `ok`；79,535 名球员、75,810 份合同、72,647 名有合同链球员（83,981 条链记录）；
100 人样本 433 条事件全部 `PARTIALLY_VERIFIED`；入库 88,021 条合同事件，
`TRANSFER_*` 与已知转会费均为 0。详见 `docs/v4.5.0/V450_REAL_SAVE_PIPELINE.md` 与
`docs/v4.5.0/REAL_SAVE_EVIDENCE.md`。

### 未验证 / 阻塞

- 当前存档身份 `ambiguous`（3 个可加载候选，缺少进程内证据）。
- 与游戏界面、FMSuperScout 内存的交叉验证未执行（`BLOCKED`）。
- 独立合同链解析器与 OCR 路线未启用（fmsave 已成功读取，`NOT_STARTED`）。

## [V4.4.6-02] - 2026-12-01

CI 根因修复与工程化基础设施。

### 修复

- **Playwright 冷启动竞态**：Vite 增加 `server.warmup.clientFiles` 预转换视图/组件/路由，
  消除首个导航的按需编译与整页重载；新增 `tests/e2e/global-setup.ts` readiness 检查
  （可选校验后端 `/api/v1/health`）；`unresolved.spec.ts` 两处模糊文本选择器改为精确匹配。
  全量 E2E 158 passed（两次），关键用例重复 5 次通过。

### 新增

- `scripts/ci/triage.py`：CI 状态分层（10 态）与根因分类（9 类）取证工具，支持 Markdown/JSON，
  `--selftest` 已接入 CI。
- `.github/pull_request_template.md`：强制填写工程验收与业务验收状态，禁止把 IMPLEMENTED
  当作 VERIFIED。

### 工程

- PR #51（V4.4.6 P0 核心完整性）7 项检查全部通过后 Squash 合并为 `a6e8480`。
- 已启用仓库 Auto Merge，并创建 `main-protection` Ruleset（id `28502811`）：
  必需检查 `Quality Gate (required)`、要求分支与 main 同步、禁止强推与删除；
  配置可从 `scripts/ci/ruleset-main.json` 复现。个人仓库不支持 Merge Queue。

## [V4.4.6] - 2026-12-01

核心完整性与自动交付防故障（Phase 0 / P0-1 ~ P0-6）。本次不新增「看起来已完成」的空模块，
只修复口径、状态机、预算与报价证据链，并把 CI 质量门禁落到代码里。

### 新增

- **覆盖证据分层**：`services/market_coverage.py`，统一 `DISCOVERED / CAPTURED / VERIFIED /
  FAILED / UNSUPPORTED / REVIEW_REQUIRED`，并单独统计 `imported / auto_captured / auto_verified`。
  CSV/JSON 导入永远不增加自动采集覆盖率。
- **扫描状态机**：`NOT_STARTED / QUEUED / SCANNING / PARTIAL / COMPLETED / BLOCKED / FAILED /
  CANCELLED`，`COMPLETED` 只能由「有明确分母且全部验证」的真实自动来源显式给出；
  窗口内存在交易不会再被标记为 `COMPLETED`。
- **窗口国家/联赛策略**：`transfer_windows.window_policies()` 覆盖英超、西甲、意甲、德甲、法甲、
  荷甲、葡超、土超、中超参考区间，并标记 `HISTORICAL / OPEN / UPCOMING / UNKNOWN`；
  修正「10 月把 2027 年冬窗当作最近冬窗」的推导错误，初始化只取最近一个已结束窗口。
- **工资预算独立判断**：`budget_affordability` 新增 `TRANSFER_FEE_UNAFFORDABLE /
  WAGE_UNAFFORDABLE / BOTH_UNAFFORDABLE / CONDITIONAL / INSUFFICIENT_EVIDENCE`，
  只有转会预算与工资预算都满足才返回 `AFFORDABLE`。
- **证据驱动报价结构**：`proposal_optimizer` 的分期比例、奖金比例、租借费比例、工资承担比例
  来自本存档真实交易（样本 ≥ 8 才算 OBSERVED），不足时退回默认模板并标记
  `DEFAULT_TEMPLATE / LOW_CONFIDENCE`；输出 A 低风险 / B 平衡 / C 高竞争力三档。
- **无人值守调度中心**：`services/collection_scheduler.py`，按存档排队 `MARKET_INIT` /
  `TRANSFER_LEARNING`，复用后台任务锁与检查点；新开关
  `SCOUTMIND_COLLECTION_SCHEDULER_ENABLED`（默认关闭）。
- **API**：`GET /api/v1/collection/scheduler/status`、`POST /api/v1/collection/scheduler/run`。
- **CI 质量门禁**：workflow 支持 `merge_group`，新增 `Quality Gate (required)` 汇总 Job，
  任一必需 Job 失败/取消/跳过都会阻断合并。

### 修复

- `market_initialization` 不再因存在交易记录把窗口标记 `COMPLETED`。
- `GlobalMarketCoverage.verified_count` 不再等于记录总数，只统计真正验证通过的记录。
- 市场学习状态接口的 `transfers` 改为分层证据统计，不再把导入数当采集数。

### 数据真实性 / 未完成

- Deal Table、存档解析、界面 OCR 仍为 **BLOCKED / UNSUPPORTED**，本次未伪造任何采集结果。
- 真实 FM27 环境验收为 **NOT_RUN**（本环境无游戏与存档），不能用 CI 全绿代替。
- 100k 合成数据性能压测与长稳定性测试为 **NOT_RUN**。

## [V4.4.0–V4.4.4] - 2026-12-01

全球转会市场学习、交易条款持续学习与有限预算智能引援。

### 新增

- **转会窗口**：`transfer_windows`，起止日期只由可信游戏日期推导；不可信时保持 NULL/UNKNOWN。
- **全球覆盖**：`global_market_coverage`，按窗口/国家/联赛/俱乐部统计；不反推全球完整。
- **结构化条款**：`transfer_clauses`，支持分期、奖金、二转分成、租借费、工资承担、买断；
  未知金额/比例保持 NULL，二转分成写入 `percentage`。
- **预算快照与推荐**：`recruitment_budget_snapshots`、`recruitment_recommendations`。
- **交易方案**：`transfer_proposals`（永久/分期/固定+奖金/租借+选项/租借+强制买断）。
- **学习评估**：`learning_evaluations`（价格误差、条款分布；样本不足返回 INSUFFICIENT_SAMPLE）。
- **状态机**：`services/transfer_event_state.py`，禁止 AGREED 直接当 COMPLETED。
- **服务**：`transfer_windows` / `market_initialization` / `transfer_clauses` /
  `club_profiles` / `budget_affordability` / `recruitment_advisor` / `proposal_optimizer` /
  `learning_evaluation`。
- **API**：`routes_market_learning.py`（市场学习、覆盖、条款、画像、预算推荐、方案、反馈）。
- **Agent 工具**：`get_global_transfer_market`、`get_transfer_window_history`、
  `get_club_transfer_profile`、`get_transfer_clause_history`、`get_player_transfer_affordability`、
  `get_budget_aware_recommendations`、`compare_transfer_structures`、
  `get_transfer_learning_evidence`、`get_learning_quality`。
- **前端**：AI 足球总监页新增「市场学习」面板；`api/marketLearning.ts`。
- **迁移**：`b4c5d6e7f8a9_v440_market_learning.py`。

### 数据真实性

- 全球历史转自动来源仍为 **BLOCKED**（Deal Table `LAYOUT_UNSUPPORTED`，存档解析/OCR 未实现）；
- CSV/JSON 导入保留为唯一真实可用历史来源；
- `global_complete` 恒为 false，未用模拟数据宣称真实全球采集；
- 身价不等于成交价；无预算时状态为 UNKNOWN 而非 0；无汇率时跨币种返回 UNKNOWN_CURRENCY。

## [V4.3.7] - 2026-12-01

游戏日期可信度与业务隔离专项：把“来源 / 可信等级 / 证据 / 失败原因”显式化，
彻底禁止系统日期或赛程日期被时间相关业务当成真实游戏日期。

### 新增

- **统一可信等级**：`GameDateTrust` = `VERIFIED_GAME_DATE` / `OCR_VERIFIED_GAME_DATE` /
  `SAVE_VERIFIED_GAME_DATE` / `SYSTEM_FALLBACK` / `UNKNOWN`；`GameClock` 新增
  `is_verified / trust / evidence / failure_reason` 并在 API 元数据中返回。
- **来源贯通**：Reader 的 `game_date_source` 经 `ScanMetadata` / `ScanPayload` /
  `protocol.ScanMeta` / `player_snapshots.game_date_source` 全链路保留，后端据此区分内存、
  界面 OCR 与存档日期，而不是统一折叠为 `protocol_game_date`。
- **业务隔离入口**：新增 `game_clock.trusted_date()` 与 `time_sensitive_available()`；
  只有经过验证的日期才参与年龄、合同剩余、合同分桶、转会窗口与近 30 天统计。

### 修复

- **合同分桶不再回退电脑日期**：`contract_monitoring` 接受 `today=None`，返回
  `available=false` 且全部归入 `unknown`，并给出“游戏日期暂不可用，部分时间相关分析已暂停”。
- **合同风险中心、续约建议、引援评分、转会雷达、转会策略、转会总览**：游戏日期不可信时
  暂停对应时间计算，而不是用系统日期静默推算。
- **球员年龄推导**：不再用 `observed_at`（现实观测时间）或电脑日期作为游戏日期。

### 保留的 BLOCKED

- 世界时钟内存字段仍未定位（构建 26620374），界面 OCR 是当前唯一真实验证来源；
- Deal Table `LAYOUT_UNSUPPORTED`、历史转会自动来源 `BLOCKED`，仅支持 CSV/JSON 导入；
- 上述结论与 V4.3.6 一致，未伪造任何交易或日期。

## [V4.3.6] - 2026-12-01

真实数据可信度专项：游戏日期多来源、球员姓名来源、分字段合同、转会 Deal Table 读取状态、存档身份多证据识别。
原则：宁可 `BLOCKED` / 未验证，也不用赛程日期、电脑日期或猜测的存档冒充真实数据。

### 新增

- **游戏日期多来源**：界面 OCR（连续 3 次一致）+ 内存候选 + 人工确认；真实环境读到 `2027-08-24`，
  内存赛程日期只作未验证候选；正式 `game_date` 仅接受 `verified`。
- **球员姓名来源**：Reader 输出 `name_status / name_source / name_verified / name_language`；
  中文名优先、英文原名保留；缺失或占位符标 `NAME_UNAVAILABLE`，不生成替代姓名。
- **分字段合同**：每名球员输出 `contract` 对象，字段独立记录 `value / status / source / reason`；
  仅到期日与工资可 `VERIFIED`，其余字段显式 `UNAVAILABLE`。
- **转会逐层诊断**：`raw_deal_records / parsed_records / identity_matched / identity_unresolved /
  deduplicated / conflicts / stored / displayed`；重复扫描幂等，多来源冲突保留既有值并告警。

### 修复

- **游戏日期不再用赛程日期冒充**：上游 `meta.gameDate` 只进入 `game_date_candidates`；
  后端协议边界再次强制：状态不是 `verified` 一律置空。
- **转会 0 条不再等于读取失败**：状态区分 `LAYOUT_UNSUPPORTED / READ_FAILED / IDENTITY_UNRESOLVED /
  PARTIAL_DATA / SUPPORTED_EMPTY / BLOCKED`；原始 Deal 记录逐条保留，解析失败标 `REJECTED`。
- **存档身份支持用户确认一次**：排除滚动备份；`save-identity --save-file <文件> --verify` 在无独占锁时
  由用户明确确认当前存档，文件锁仅作辅助证据。
- **不伪造转会日期**：已达成转会缺少生效日期时告警并跳过业务行，原始记录仍保留。

### 数据库

- 迁移 `d1e2f3a4b5c6`：`player_snapshots` / `player_availability` 日期来源字段、
  `import_jobs.transfer_read_status` / `transfer_counts_json`、新表 `raw_deal_records`；
- 迁移 `e2f3a4b5c6d7`：球员姓名来源与验证状态；
- 迁移 `f3a4b5c6d7e8`：`player_snapshots.contract_fields_json`；
- 转会逐层计数复用 `transfer_counts_json`，无需新表。全部可回滚。

### 已知限制

- **世界时钟内存字段未定位**：构建 26620374 上未找到可验证的世界日期内存字段；正式游戏日期
  依赖界面 OCR（真实环境已验证 `2027-08-24`），赛程日期只作未验证候选。
- **Deal Table 布局不支持（LAYOUT_UNSUPPORTED）**：身份匹配 0 条，20,619 条哨兵/日期形态候选
  未通过身份校验，不当作 Deal 记录；转会数据仍为空，但会明确报告读取能力问题并附逐层计数。
- **历史转会来源（BLOCKED）**：没有可靠的受支持导出通道；只能通过 CSV/JSON 手工导入。
- **A→B→A（PASS，REAL）**：埃弗顿 → 北京国安 → 埃弗顿真实切换；两次身份均 `verified`，
  B（18,614 人）与 A（57,081 人）数据不串；切回 A 时旧指纹因文件重写安全失效并重新确认。

## [V4.3.5] - 2026-11-30

真实 FM27 环境验证、大存档性能与 Windows 发布就绪：真实埃弗顿/北京国安存档验证、导入性能优化、已知限制固化。

### 修复

- **真实存档版本号落库**：导入真实扫描载荷时，若 `fm_saves.game_version/game_build` 为空，则用载荷中的 `game.version/build` 补全（不覆盖已有值），修复真实存档显示“未检测到版本”。
- **大存档导入性能**：属性值改为按快照批量写入；新增 `NameBirthLookup` 以内存字典替代逐行“姓名+生日”回联表查询，消除首次导入的 O(n²)。真实 59k 存档导入 635 s → 140 s（约 4.5×）。

### 验证

- 真实数据：埃弗顿 59,131 人（扫描 34.1 s）、北京国安 18,614 人（扫描 5.3 s）。
- 官方中文名覆盖率 38.07%（22,510/59,131），无 AI 翻译；未命中回退英文原名。
- 真实 Deal Table 读取 BLOCKED（上游 0 deal-records）；实时复验（2027-08-21）PA 稳定（6/56,658）。
- 详见 `docs/v4.3.5/`。

## [V4.3.4] - 2026-11-30

FMSuperScout 核心专项研究与选择性升级：上游 1.7.4、快照与成长审计、Deal Table 冲突标记、Reader 文件安全、角色与身价模型研究。

### 新增

- **上游 1.7.4**：`Fields.VerifiedMinors {0,1}` + `IsVerified`；`Dumper` 使用 `IsVerified` 判定版本，替换重试提升为 12 次 / 间隔 ≤2s；保留 `OutDir` 环境变量覆盖补丁并参数化重试供测试。
- **Deal Table 冲突标记**：同一球员出现第二个“已达成未执行”目标时，两条记录全部保留，并在导入结果写入“存在多条已达成未生效交易，全部保留待核实”。
- **Reader 输出文件安全**：`ScanWriter` 增加 `ReplaceWithRetry`（6 次 / 间隔 ≤250ms），失败时保留 `.tmp` 与上一份有效文件。
- **专项测试**：上游升级 6 项、快照/成长 4 项、Deal Table 7 项、`ScanWriter` 文件安全 4 项。

### 变更

- 版本闸门：FM27.1 构建 `26620374` 为 verified；`26577676` 为 candidate，拒绝扫描。
- 桌面安装包版本元数据由 `4.2.8` 对齐到 `4.3.4`；`docs/THIRD_PARTY_NOTICES.md` 更新到上游 v1.7.4。
- 角色评分、身价模型只输出对比研究，未替换现有模板与权重。

### 验证

- 详见 [docs/v4.3.4/V434_TEST_REPORT.md](docs/v4.3.4/V434_TEST_REPORT.md)：.NET 两套测试、后端全量、前端构建、Playwright。
- 真实 FM27 存档验证、18k/60k/74k 性能为 `NOT_RUN`；历史已完成转会仍为 `BLOCKED`。

## [V4.3.3] - 2026-11-30

真实数据源突破与稳定性收口：修复 CI 回归、接入“已达成未执行”转会、重建官方中文名词典并统一中文优先显示。

### 新增

- **已达成未执行转会**：`UpstreamDumpMapper` 将上游 `transferTo/transferDate` 映射为协议 `agreed_transfer`，
  后端以 `status=agreed` 导入，新增 `coverage.agreed_transfers` 与明确警告；**不计入已完成支出**。
- **中文姓名构建工具**：`tools/build_player_names_zh.py` 支持 `--fm-install-dir/--user-data-dir/--input/
  --output/--audit-output/--dry-run`，自动检测 Steam 与两套用户数据目录，构建前备份、原子写入、输出覆盖率/冲突/
  未识别/来源审计 JSON。
- **性能压测脚本**：`tools/benchmark_v433_players.py`（只读）输出 18.6k / 74.5k 真实存档的 P50/P95 延迟。
- **回归用例**：CA 筛选返回第一页、多条件翻页、快速连续修改、中文姓名默认隐藏英文原名。

### 修复

- CA 筛选在翻页/排序后丢失（`@change` 改为 `@input` + 防抖；Vite `optimizeDeps.include`；Playwright `workers: 1`）。
- Agent 任务 `completed` 但 `report=None`：`finalize_report` 在 completed / stale_context 两个分支同事务写入
  `final_result_json`。
- 中文姓名构建工具硬编码开发者绝对路径；同时修复“只扫 Documents 目录导致覆盖率下降”的问题。
- 存档渲染缓存混入俱乐部/赛事名或串到他人姓名：新增 CJK 键过滤、词表冲突过滤与歧义清理。

### 变更

- `PlayerName.vue` / `playerDisplayName`：默认只显示中文；新增 `showOriginal`（默认 false），详情页/抽屉/对比详情开启。

### 数据

- 真实词典重建：exact 6,259（含 1,556 条历史继承）、shared 230,146、first 1,104、last 1,245；本次观测名覆盖率 89.85%。
- 真实存档中文覆盖率：save 2 **39.36%**（25,546/64,900）、save 3 **38.54%**（7,032/18,247）；缺失回退英文。

### 验证

- 真实 LLM 联调（2026-11-30）：智谱 GLM `glm-4-flash`（OpenAI 兼容），直连探针 200、真实 Agent 任务
  `mode=llm-planned`；`glm-4.7-flash` 当前返回 429/1305，自动降级为可用模型。API Key 仅保存在本地
  `backend/.env`（已 gitignore），未提交。

### 未完成

- 历史已完成转会：**BLOCKED**（上游只扫 AGREED；存档/运行时无可验证布局）。
- PostgreSQL 本地迁移、干净 Windows 安装/升级/卸载：**NOT_RUN**。
- 100k 规模性能：**NOT_RUN**（仅用真实 18.6k / 74.5k 存档实测）。

## [V4.3.2] - 2026-11-30

统一当前俱乐部上下文、Agent 任务隔离、九段式 AI 总监、转会需求与七维适配、阵容角色/风险中心、
数据可信度 8 状态与可回滚修复。

### 新增

- **统一上下文**：`GET /api/v1/context/current`，聚合存档、经理身份、俱乐部、联赛、赛季、游戏日期、
  阵容/财务/战术数据版本、最近诊断、最近同步与当前任期未采纳建议。
- **Agent 任务隔离**：`agent_tasks` 新增 `club_id / career_spell_id / context_version / data_version /
  manager_identity_status`；执行前、恢复前、发布前三处校验；新增 `stale_context` 终态。
  旧俱乐部报告保留在任务历史，不写入当前 `AiReport` / `AgentMessage`。
- **九段式总监**：`GET /api/v1/director/brief` + 前端九段式工作台（证据折叠、置信度、缺失说明）。
- **转会智能**：`GET /recruitment/needs`（阵容自动需求）、`GET /transfer/fit/{id}`（七维适配）、
  `GET /transfer/renewal/{id}`（续约 vs 出售）。
- **阵容与发展**：`GET /squad/roles`、`GET /squad/risk-center`、`GET /development/plan`。
- **市场知识**：`GET /market/knowledge`；新增 `season_label / is_current_season / historical_reference /
  knowledge_scope`。
- **数据可信**：`GET /data-quality/trust-v2`（8 状态）；修复预览/应用/历史/回滚；新表 `data_repair_records`。
- **索引**：`ix_transfer_save_season_status`、`ix_agent_tasks_save_status`。

### 修复

- 俱乐部切换后旧任务可能以 `completed` 覆盖新俱乐部结论 → 改为 `stale_context` 且不写当前报告。
- 历史市场样本可能被误读为当前赛季事实 → 显式年份与 `historical_reference` 标注。
- 风险中心不再把伤病/预算未知隐式当作健康。
- 迁移首次尝试重复创建 `ix_instance_save_club`（b8f3 已存在）→ 移除重复创建。
- Playwright mock 返回空简报导致前端 `warnings.length` 渲染异常 → 可选链与默认值。

### 测试

- 后端：**1012 collected / 1008 passed / 4 skipped / 0 failed**（新增 39 项）。
- 前端：`npm run build`、`npx vue-tsc --noEmit`、Playwright **154 passed**（新增 1 条九段式用例）。
- .NET：`dotnet build ScoutMind.sln -c Release` 通过。
- SQLite：`upgrade head → downgrade f7a8b9c0d1e2 → upgrade head` 通过，head 为 `c0d1e2f3a4b5`。
- 十个真实业务场景：`backend/tests/test_v432_release_scenarios.py` 全过。
- 真实 FM27 A→B→A、真实转会写入：`BLOCKED`；PostgreSQL 16 与三档分辨率人工走查：`NOT_RUN`。

## [V4.3.1] - 2026-11-29

真实数据姓名、经理身份、俱乐部切换与持续诊断收口。

### 新增

- **游戏内官方中文名**：`backend/app/localization/` 离线词表（`lang_db.dat` + 比赛录制 + 存档渲染缓存），
  球员列表/详情/阵容/发展/表现/转会/关注/AI 总监统一输出 `name_zh`、`name_original`、`name_source`、`name_verified`；
  真实样本覆盖率 41.02%，缺失回退英文，不做 AI 翻译。
- **经理身份状态机**：`VERIFIED / PENDING_CONFIRMATION / CHANGED / UNAVAILABLE / CONFLICT`，
  `GET /api/v1/squad/career` 返回 `identity`。
- **俱乐部切换编排**：`sync_career_with_context()`，切换后自动重建新俱乐部诊断；A→B→A 保留三段任期。
- **持续诊断 v2**：`squad-diagnostics-2` 使用内容指纹（阵容/能力/合同/工资/可用性/身价/战术），
  输出 `affected_modules` 与 `affected_sections`，内容未变不重复写入。
- **AI 总监首屏**：当前经理、俱乐部、游戏日期、身份状态、最近诊断、Top 3 问题与切换提示。

### 测试

- 新增 `backend/tests/test_v431_identity_and_diagnostics.py` 17 项；相关回归 63 项通过；全量 973 项（970 passed / 3 skipped / 0 failed）。
- **状态机修复**：`CHANGED` 作为正式状态返回；旧俱乐部证据不再串入新任期；手动来源正确记为 `manual`；
  切换信号不再被 `manager_identified` 覆盖；俱乐部 UID 字符串比较；俱乐部一致性纳入冲突判定。
- 前端 `npm run build`、`vue-tsc --noEmit`、Playwright 153 项全部通过。
- 真实 FM27 经理读取、真实 A/B/A、真实界面中文名抽查：`BLOCKED` / `NOT_RUN`。

## [V4.0-02] - 2026-11-28

核心业务页面 UI/UX 深度重设计（纯前端，不改后端 API / 数据库 / 存档隔离 / 自动修复 / Agent 工具）。

### 新增

- **共享组件**：`InsightPanel`（结论面板，含 tone/badge/footnote）、`StatStrip`（紧凑指标条）、`types/ui.ts`。
- **球员探索**：`球探概览` 结论、指标条、主筛选精简、「更多筛选」与「价值分布」折叠。
- **球员详情**：规则生成的「决策摘要」、分组锚点导航（能力 / 表现与成长 / 转会与估值 / 状态与合同）。
- **球员对比**：「差异结论」、领先值与差值标记，雷达图后置。
- **引援机会**：「引援结论」、Top3「优先机会」卡（等级/评分/强项/风险/成本/覆盖率）。
- **转会情报**：「转会情报摘要」、成交事件前置；资金流向卡保留。
- **AI 足球总监**：「总监简报」、7 类任务卡、报告化（目标 → 指标 → 依据 → 风险与缺口 → 下一步 → 来源）。
- **AI 球探助手**：「常用任务」输入条、结论/依据/相关球员·下一步标签。
- **AI 转会总监**：「当前任务与结论」、指标条、分区导航；报价仍由确定性引擎计算。
- **游戏数据**：「同步状态」结论与指标；高级工具保持默认折叠。
- **存档管理**：存档状态、存档卡片列表、带在途任务风险提示的切换确认；身份证据/闸门/审计收进高级折叠。

### 测试

- 新增 `frontend/tests/e2e/v4.0-02-ui.spec.ts` 7 条界面契约，全部通过；
- `npm run build`（vue-tsc + vite）通过；全量 Playwright 65 passed / 0 failed（基线 58）；
- 真实 FM27 页面验收 `NOT_RUN`；报告与 mock 标注截图见 `docs/reports/V4.0-02-UI-UX-REPORT.md`、`docs/v4/screenshots/`。

## [V3.3.2-05.1] - 2026-11-27

AI 转会总监扩展（Release Candidate）：全局机会雷达、成交策略学习、机会评分、租借报价与状态提醒。

### 新增

- **机会雷达** `/transfer-director`（机会雷达页签）：扫描全部可读球员，区分已确认状态（挂牌/可租借/解约挂牌/合同到期）与 AI 推测机会；记录首次发现、撤销、重新出现、合同分桶变化历史；提醒按球员+类型去重。
- **机会数据表** `transfer_opportunities` + `transfer_opportunity_events`（migration `e7c2b9a41f60`）：机会快照可由重扫重建，事件只追加；每名球员一个主机会用于无重复分页。
- **成交策略学习**：案例由 `transfer_history` + `transfer_fee_components` + `loan_records` + 已完成谈判确定性推导；相似案例匹配返回共同点与差异；规则归纳在样本 <3 时拒绝下结论；演示数据标记 `case_origin=demo`。
- **机会评分**：实力/阵容适配/机会强度/财务可行四维；缺失维度为 NULL 并降低置信度；输出强烈推荐/值得考察/可租借/长期潜力/暂不推荐分组。
- **租借三套报价**：低成本（1% 租借费+30% 工资）、发展型（3%+50%+选择权买断）、租借后买断（5%+70%+强制买断）；`transfer_offers` 新增 `loan_fee/wage_contribution_pct/buy_option_fee/buy_obligation_fee/loan_months`。
- **AI 工具 3 个**：机会雷达、成交策略案例、租借报价。
- **前端三页签**：机会雷达、成交策略、报价工作台（含租借报价子页签、机会详情抽屉、提醒列表）。

### 数据能力（真实存档 62,229 人）

- 扫描生成 35,086 条机会（主机会 30,991）：已挂牌 711、可租借 1,619、解约挂牌 2,625、合同 ≤24 个月 30,122、AI 推测 9。
- 离队意愿、转会预算、出场统计：来源不支持，接口显式标记 `unsupported`，不参与评分。
- 俱乐部归属仅 172 人有值，界面显示"未知"；历史成交 0 条，策略案例 `BLOCKED_BY_SOURCE`。
- 首次扫描 18.7 s、重复扫描 9.9 s（幂等：不重复事件与提醒）。

### 测试

- 后端新增 14 个用例（扫描/三值语义/状态变化与幂等/推测边界/存档隔离/筛选与主机会/撤销与合同提醒/租借报价/策略案例/相似匹配/样本不足/API）；全量 757 收集：754 passed / 3 skipped / 0 failed；
- 前端 `vue-tsc --noEmit && vite build` 通过（14.71 s）；Playwright 全量 42 passed，其中 V3.3.2-05 用例 10 个（新增雷达、提醒、策略、租借 4 个）；
- 迁移 `e7c2b9a41f60` 在临时库完成升级/降级/再升级往返；真实库副本升级并通过真实数据验收；Windows 桌面包构建通过（27.4 MB，SHA256 `67316137…4c0822`）。

## [V3.3.2-05] - 2026-11-27

AI 转会总监（AI Transfer Director，Release Candidate）：合同/条款读取、确定性买卖报价、真实谈判记录与复盘。

### 新增

- **AI 转会总监工作台** `/transfer-director`：转会情报、AI 买入报价、AI 出售报价、合同与条款、谈判记录五个页签；球员详情页新增「AI 交易分析」入口。
- **确定性报价引擎** `app/services/transfer_director.py`：买入（保守/竞争/快速）与出售（快速/合理/价值最大化）各三套方案，因子包含合同剩余、年龄、CA、挂牌状态；预算不足只标记不编造；估值样本不足时明确拒绝区间。
- **真实谈判记录**：`transfer_negotiations` + `negotiation_events`（migration `c1a4e7f92b30`），状态机、终态保护、事件幂等与复盘；只写本地数据库，不提交游戏内报价。
- **交易状态历史** `transfer_status_history`：pending/agreed → completed 等变化只追加，重复导入不新增。
- **条款来源与计划**：`transfer_fee_components` 新增 `source/confidence/payment_schedule`；`loan_records` 新增租借费、工资承担、买断费用与条款状态（全部 nullable）。
- **AI 工具 10 个**：合同、转会历史、俱乐部汇总、条款、预算（明确不可用）、估值、买入/出售报价、记录谈判事件、复盘；工具层拒绝模型传入存档 ID。

### 数据能力（真实存档 62,229 人）

- 合同：周薪 81.2%、到期日 82.8% 可自动读取；挂牌 1,558 条、可租 6,491 条。
- 历史转会、成交费用、租借/买断条款：真实存档 0 条，来源不提供，状态 `BLOCKED_BY_SOURCE`，不伪装可用。

### 测试

- 后端新增 14 个用例（报价确定性、预算、条款来源、状态历史、谈判状态机/幂等/复盘、存档隔离）；
- 前端 `vue-tsc --noEmit && vite build` 通过；Playwright 新增 6 个用例；
- 迁移 `c1a4e7f92b30` 在临时库完成升级/降级/再升级往返，真实库副本升级通过。

## [V3.3.2] - 2026-11-27

查询性能深度优化 + 全局搜索升级 + AI 足球总监（Release Candidate）。PR [#25](https://github.com/hukun2005/scoutmind-fm27/pull/25)。

### 新增

- **AI 足球总监** `/director`：阵容补强、球员培养、出售/外租、引援计划、关注名单、年龄结构六类结构化分析；结论、规则计算、推断与缺失数据分开展示；推荐卡片可跳转球员、加入关注、加入对比，不自动改动游戏或数据库状态。
- **全局搜索升级**：新增「关注」分类（名单/状态/备注），球员支持位置代码与当前俱乐部名，俱乐部支持国家/联赛，转会支持类型/状态/日期；命中片段高亮、最近访问（本地按存档隔离）、Ctrl+K 与键盘导航。
- **查询缓存** `app/services/query_cache.py`：覆盖度、阵容统计、引援评分按 `存档 + 数据版本` 缓存 60 秒，导入或战术模板变化立即失效。
- **最新快照引用** `player_instances.latest_snapshot_id`（migration `b8f3d2a6c1e9`）：导入时维护，历史回补不覆盖新数据；读取端对空引用保留聚合回退。

### 修复

- **引援推荐在 6 万人存档报 `too many SQL variables`**：国籍查询改为按需分批；俱乐部改用候选自带 `club_id`。
- **引援推荐 O(N²)**：每名候选重复构建评分上下文改为只构建一次。
- **引援推荐属性加载过多**：先过滤再按 500 个快照一批加载命中球员属性。
- **俱乐部首次创建丢失联赛/国家/声望**：新建时写入扫描提供的字段，搜索和阵容展示不再永远为空。

### 性能（真实存档 62,229 人 / 195,593 快照）

- 球员列表 474 → 188 ms（冷）/ 118 ms（热）；搜索 476 → 201 / 127 ms；覆盖度 220 → 68 / 0.2 ms。
- 引援推荐从不可用 → 可用；按位置过滤首次约 4.0 秒，缓存命中 0.5 ms。

### 测试

- 新增 V3.3.2 后端用例：最新快照、搜索分类、AI 总监、缓存失效、migration 回填/降级；
- 前端 `vue-tsc --noEmit && vite build` 通过；Playwright 新增 2 个用例，完整 32 个用例通过；
- 真实存档只读验收 13/13 PASS（搜索、总监 6 类问题、存档隔离），详见 `docs/reports/V3.3.2_RELEASE_CANDIDATE_REPORT.md`。

## [V3.3.0] - 2026-11-26

一键数据体验 + 自动数据修复（One-Click Data Experience + Automatic Data Repair）。

### 新增

- **统一导入引擎** `app/datahub`：识别 → 解析 → 校验 → 匹配 → 修复 → 去重 → 事务导入 → 导入后验证 → 审计。
- **自动识别**：扫描 JSON、NDJSON、FMSuperScout 导出自动分流；阵容名单 CSV 明确引导到对应入口；UTF-8 / GB18030 编码回退，不静默替换字符。
- **三级修复**：
  - Level 1 确定性标准化（空白、空值、日期、数字字符串、枚举大小写、旧字段名、完全重复行）；
  - Level 2 有依据补全（稳定 UID 复用、同存档唯一俱乐部名 → uid），歧义不猜；
  - Level 3 隔离（缺姓名、非法枚举、未知状态等），不写入正式数据。
- **修复审计表** `data_repair_audits`（migration `c3f5a1b7d9e2`）：保留前后值、规则与规则版本、批次、来源、结果；只追加、不可覆盖。
- **数据中心 API**：`GET /data-hub/status`、`POST /data-hub/import`、`GET /data-hub/repairs`、`GET /data-hub/capabilities`。
- **数据中心 UI**：游戏连接 / 文件导入 / 数据状态三块；6 阶段进度；统一结果页；技术信息折叠到“开发者诊断”。
- **全站普通人视角**：中文导航分组；新增系统设置页（常用信息优先，内部凭据折叠）；首页/球员中心区分“没有数据”与“筛选无结果”，并提供同步或清除入口。

### 保障

- 复用既有 `ScanImporter` 的事务、幂等（`save_id + scan_id` / `operation_id`）、取消状态机与写栅栏；
- 修复审计与业务写入同一事务，失败一起回滚；重复导入不重复写审计；
- Level 2 查询全部按 `fm_save_id` 过滤，禁止跨存档；导入后校验批次快照与转会归属；
- 旧接口 `/imports/scan`、`/imports/fmscout`、`/imports/squad-csv`、`/imports/transfers` 行为不变。

### 测试

- 新增 data-hub 用例 34 个（识别、修复、引擎、API），全部通过；
- 针对性回归覆盖导入、并发、事务安全、FMSuperScout 适配、未解析球员、canonical 治理、质量规则，全部通过；
- 前端 `vue-tsc --noEmit && vite build` 通过，Playwright 16 / 16 通过（含 3 档分辨率无横向溢出）；
- SQLite 迁移升级 → 回滚 → 再升级通过，`scripts/check_migration_safety.py` 通过；
- 临时数据库全链路冒烟通过（自动修复 15 条、去重 1 条、隔离 1 条、二次导入幂等、验证 PASS、数据中心页面渲染 PASS）。
- 真实 FM27 一键导入验收：`NOT_RUN`（验收时游戏未运行）。

## [V3.2.9.2] - 2026-11-26

首版公开发布前稳定性收口（First Public Preview）。PR #14 + 本分支发布工程修复。

### 修复

- **存档切换后旧确认仍可写入（High）**：切换存档立即失效旧确认，确认绑定 generation，跨代写入被拒绝；真实 FM27 A/B/A（generation 1→2→3）验收通过。
- **`GET /api/v1/transfers` 500（High）**：列表接口引用未定义的 `all_rows`，每次请求都抛 `NameError`；改为在全量筛选集上计算覆盖率。
- **`/transfers` 的 `sort` 被静默忽略（Medium）**：支持 `transfer_date` / `effective_fee` 双向排序，非法字段返回 `400 invalid_sort`；`effective_fee` 空值排末尾，分页稳定。
- **审核并发写入（Medium）**：审核操作加入乐观锁与幂等键，重复提交不产生双重写入。
- **同名候选被截断（Medium）**：同名球员候选完整返回。
- **发布包端口误判（Medium）**：启动脚本先检查端口占用，避免健康检查连到其它实例并误报成功。
- **停止脚本找不到进程（Medium）**：按实际监听端口记录 PID，并按命令行中的发布包路径校验归属。

### 新增

- Verified 生命周期账本：确认、撤销、冲突全程可追溯。
- 转会证据关联与审核审计落库。
- 高频查询索引（转会、候选、采集、身份）。
- `GET /api/v1/transfers` 13 个回归测试：分页、筛选、排序、非法排序、空结果、缺失费用、附加条款、多存档隔离、列表与统计一致性、覆盖率跨页稳定。
- Windows 发布工程：`scripts/build-release.ps1`、`Start-ScoutMind.ps1`、`Stop-ScoutMind.ps1`、`Check-Environment.ps1`、`Backup-Database.ps1`、`backup_sqlite.py`。
- 后端可选托管生产前端（`SCOUTMIND_FRONTEND_DIST`）：单端口提供 API 与界面，刷新深链不 404，`/api/*` 未知路径仍返回 404。
- `config/app.example.json`、`docs/release/v3.2.9.2/` 发布文档。

### 迁移

- `b2c3d4e5f6a7`：身份审核并发与审计（PR #14）。
- 本分支未新增 migration；升级路径、重复升级与回滚均验证通过。

### 测试

- 后端 658 个用例 0 失败；FMReader 334、Reader 57、Agent 38；前端构建 + Playwright 9/9。
- 真实 FM27：`status` / `probe` / `scan`（44,144 名球员）/ 导入 / 重复上传去重全部通过。

## [V3.2.7.4] - 2026-11-25

真实运行闭环与 PR #8 最终审核。

### 修复

- **身份切换后新会话不可写（High）**：`rotate_generation` 未保留新会话，已传 `next_session_id` 并加回归测试。
- **采集入口缺少 Write Fence（Medium）**：`POST /captures`、`PATCH /captures/{id}` 现在与导入一致，提交前 `assert_current`。
- **operation 幂等未绑定 payload（Medium）**：同 operation 不同内容返回 `409 operation_conflict`；同 scan 不同内容返回 `409 scan_payload_mismatch`；被拒绝 operation 重放返回 `409 operation_rejected`。
- **Agent 启动恢复无上下文上传（Medium）**：新增 `.context.json` 固定任务上下文；缺失/损坏或指纹不一致直接隔离。

### 新增

- Worker 取消状态机：`queued → cancelled`（原子）、`running → cancel_requested → cancelled`；新增 `POST /imports/{id}/cancel`、`attempt_count`、`cancel_requested_at`、`cancelled_at`、`cancellable`。
- 启动恢复审计：`worker_recovered`、`backend_restarted`。
- 审计事件：`identity_verified`、`identity_conflict`、`session_created`、`write_accepted`、`network_reconnected`。
- Desktop Agent：`diagnostics`、`jobs list|inspect <scan_id>`、`network status`；连接失败单次 500ms 退避。
- 前端：`SaveIdentityView` 增加 Worker/网络只读诊断（任务状态、尝试次数、心跳、重连与重启计数）。
- `tools/runtime-acceptance/`：一键运行期验收（环境检查、存档隔离、Worker 栅栏、operation 幂等、断网模拟、证据脱敏汇总）。

### 迁移

- `b5d9c2e7f4a1`：`import_jobs.status` 加宽至 32，新增 `attempt_count`、`cancel_requested_at`、`cancelled_at` 与 `ix_import_jobs_status`；downgrade 先收敛状态再收窄。

### 文档

- `docs/evidence/v3.2.7.4/`：Phase 0 审计、PR #8 审核、CI/数据库/写入栅栏/取消/网络/真实 FM27 验收、RT 矩阵、最终报告。

### 已知限制

- `/imports/fmscout`、`/imports/transfers/history` 仍走 legacy 允许策略（PARTIAL，计划 V3.2.7.5 收紧）。
- 取消信号为进程内事件，单写进程部署假设。
- 真实 FM27 A/B、断网、重启验收：2026-11-25 真实执行，`REAL_FM27_ACCEPTANCE_FAIL`——A 通过，B 出现跨存档污染（D-01：扫描报文无存档标识 + Agent 不传目标存档，B 写入 A 的 `save_id`）；C/D/E 未执行。
