# V4.4.0 Phase 0：现有能力审计

- 审计时间：2026-12-01
- 基线分支：`feature/v4.3.6-game-date-transfer-identity`
- 基线 HEAD：`826cd26`（V4.3.7 验收提交）
- 工作区：干净（审计时无未提交文件）
- 真实环境：FM27 build 26620374 / 插件 27.1.0+2505117 / 布局 FM27_1 / 简体中文
- 真实存档：A `hu kun-埃弗顿.fm`（57,081 球员）、B `hu kun-北京国安.fm`（18,614 球员）

## 一、结论摘要

| 能力 | 现状 | 结论 |
|---|---|---|
| 历史转会主表 `transfer_history` | `models.py` L375-427 | 已存在，可直接复用 |
| 条款/费用组成 `TransferFeeComponent` | L486-503 | 已存在，字段不足以承载含百分比/强制买断的完整条款 |
| 原始 Deal 层 `RawDealRecord` / 来源 / 导入批次 | L429-484 | 已存在，可直接复用 |
| CSV/JSON 历史导入 | `ingestion/transfer_history.py`、`api/routes_transfer_history.py` | 已存在，作为兜底来源保留 |
| 市场统计分析 | `services/market_knowledge.py` | 已存在（赛季→同存档→跨存档回退 + 样本量/置信度） |
| 在线学习事件/会话/动态 | `TransferLearningSession/Event/Activity`、`services/transfer_learning.py` | 已存在，可直接复用 |
| 俱乐部画像 `ClubTransferProfile` | L2106-2127 | 已存在但仅 `stats_json` 聚合，无买方/卖方/租借分栏与时间衰减的独立字段 |
| 机会/谈判/反馈 | `TransferOpportunity*`、`TransferOffer`、`TransferNegotiation`、`TransferFeedback`、`DecisionRecord` | 已存在，可复用 |
| 后台任务与断点恢复 | `BackgroundTask`、`services/background_scan.py` | 已存在（状态机、锁、检查点、取消、重试） |
| 游戏日期可信模型 | `services/game_clock.py`（`GameDateTrust`、`trusted_date`） | 已存在，窗口计算必须复用它 |
| 存档隔离 | `services/save_identity.py`、`uid_scope.py` | 已存在，A→B→A 已真实验证 |
| Deal Table 真实历史转会 | `LAYOUT_UNSUPPORTED`，身份匹配 0 | **真实自动来源 BLOCKED** |
| 全球窗口模型 `TransferWindow` | 不存在 | 需新建 |
| 全球覆盖 `GlobalMarketCoverage` | 不存在 | 需新建 |
| 结构化条款 `TransferClause` | 不存在（仅 `TransferFeeComponent`） | 需新建 |
| `RecruitmentBudgetSnapshot` | 不存在 | 需新建 |
| `RecruitmentRecommendation` | 不存在 | 需新建 |
| `TransferProposal` | 不存在（仅有 `TransferOffer` 报价记录） | 需新建 |
| `LearningEvaluation` | 不存在 | 需新建 |
| 9 个 AI 工具（任务书 §九） | 均不存在 | 需新建 |

## 二、可复用代码

1. `app/services/market_knowledge.py#collect_market/market_baseline`
   - 已实现「只统计 completed 且金额已披露、排除 synthetic、样本量与置信度、跨存档回退」。V4.4.0 的初始市场知识直接调用它，不重写统计。
2. `app/services/game_clock.py#trusted_date/resolve`
   - 窗口日期必须用可信游戏日期推导；`SYSTEM_FALLBACK`/`UNKNOWN` 时窗口不得标记 VERIFIED。
3. `app/ingestion/transfer_history.py#import_transfer_file`
   - CSV/JSON 是 `HistoricalTransferSource.D` 的实现，保留为真实可用的导入来源。
4. `app/services/background_scan.py`
   - 采集任务的暂停/继续/断点/取消/重试复用其 `BackgroundTask` 机制。
5. `app/services/transfer_learning.py`
   - 学习事件指纹与 `learning_eligible` 口径（只有真实成交/租借可进入价格统计）复用。
6. `app/services/save_identity.py`
   - 所有新增表统一带 `fm_save_id`，读写前校验存档上下文。

## 三、已有接口与模型是否满足目标

- **不满足**：缺「转会窗口」维度，现有 `Transfer.season` 只能表示赛季，不能表示 SUMMER/WINTER 与窗口起止。
- **不满足**：`TransferFeeComponent` 无 `currency/percentage/mandatory/verification_status/raw_value`，无法表达「强制买断」「二转分成百分比」等条款。
- **不满足**：无预算快照与推荐结果持久化，无法做「预算调整→重算→反馈」闭环。
- **不满足**：无学习评估表，无法量化价格预测误差、条款偏好准确率。
- **可复用**：`DecisionRecord` 可承接 V4.4.4 的决策反馈（建议→采纳→真实结果）。
- **可复用**：`ClubTransferProfile` 作为画像主键容器，V4.4.2 在其 `stats_json` 内实现买方/卖方/租借分栏与时间衰减，避免重复建表。

## 四、真实数据能力边界（必须如实保留）

| 数据 | 状态 | 说明 |
|---|---|---|
| 球员姓名 | VERIFIED | 57,127 条有效 |
| 合同到期日 | VERIFIED | 49,871 条 |
| 工资 | VERIFIED | 48,993 条 |
| 其余合同字段 | UNKNOWN | 读取器未提供 |
| Deal Table 历史转会 | **BLOCKED** | `LAYOUT_UNSUPPORTED` |
| 历史转会自动来源 | **BLOCKED** | 需 CSV/JSON 导入 |
| 全球历史交易覆盖 | **PARTIAL / BLOCKED** | 只能基于已导入数据，不能宣称全球完成 |
| 当前预算 | UNKNOWN | 存档未提供，需用户输入或标注 UNKNOWN |

## 五、V4.4.0–V4.4.4 执行计划

1. V4.4.0：新增 `TransferWindow`、`GlobalMarketCoverage`、`TransferClause`；实现窗口推导、可恢复采集任务、覆盖报告、初始市场知识（复用 `market_knowledge`）。
2. V4.4.1：状态机 `OBSERVED→CANDIDATE→AGREED→VERIFIED_*`，条款采集写入 `TransferClause`，复用 `TransferLearningEvent` 幂等。
3. V4.4.2：买方/卖方/租借画像分离 + 时间衰减 + 样本/置信度 + 学习评估。
4. V4.4.3：预算四桶模型（即时/确定未来/条件/潜在）、有限预算推荐。
5. V4.4.4：多结构方案比较、决策反馈（复用 `DecisionRecord`）、离线回测/Shadow。
6. 工程：API、9 个 Agent 工具、前端入口、迁移、测试、文档、PR。

**禁止事项**：不得把 `SYSTEM_FALLBACK` 日期用于窗口；不得把身价当成交价；不得把 AGREED 当 COMPLETED；不得用模拟数据宣称真实全球采集完成。
