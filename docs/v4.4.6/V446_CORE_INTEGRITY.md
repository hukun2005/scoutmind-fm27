# V4.4.6 核心完整性（Phase 0 / P0-1 ~ P0-6）

本文件只描述**已经实现并通过自动化测试**的内容；未实现或未验证的部分在最后一节明确列出。

## 1. P0-1 覆盖统计口径

`backend/app/services/market_coverage.py`

| 状态 | 含义 |
| --- | --- |
| `DISCOVERED` | 记录已入库 |
| `CAPTURED` | 结构化字段可用（日期、球员、至少一方俱乐部、币种） |
| `VERIFIED` | `status=completed` 且置信度 ≥ 0.5，来源非合成 |
| `FAILED` | 状态 unknown/cancelled 或字段缺失 |
| `UNSUPPORTED` | 合成/演示数据或来源不支持历史交易 |
| `REVIEW_REQUIRED` | 低置信度或缺币种，需要人工复核 |

同时单独统计：

- `imported`：CSV/JSON/手工导入（**不增加自动覆盖率**）；
- `auto_captured` / `auto_verified`：只有 `reader / live_reader / deal_table / ocr / save_parse`
  等真实自动来源才算；
- `unclassified`：来源未登记，既不算导入也不算自动覆盖。

`global_market_coverage` 的 `verified_count` 不再等于记录总数；`coverage_summary` 返回
`global_denominator`（存档俱乐部总数 / 已发现俱乐部数 / `complete`），`global_complete`
恒为 `false`，除非出现有真实分母的自动来源。

## 2. P0-2 扫描状态机

`NOT_STARTED → QUEUED → SCANNING → PARTIAL / COMPLETED / BLOCKED / FAILED / CANCELLED`。

- 非法跳转抛 `InvalidScanTransition`；
- **窗口内存在交易不等于 `COMPLETED`**；
- `COMPLETED` 需要：自动来源可用、声明完整覆盖、存在已验证记录；
- 当前所有真实来源都不满足，因此初始化结果只会是 `PARTIAL` 或 `BLOCKED`。

## 3. P0-5 转会窗口

`transfer_windows.window_policies()` 提供国家/联赛参考区间：

| key | 夏窗 | 冬窗 |
| --- | --- | --- |
| ENG | 06-14 ~ 09-01 | 01-01 ~ 02-02 |
| ESP / ITA | 07-01 ~ 09-01 | 01-02 ~ 02-02 |
| GER | 07-01 ~ 09-01 | 01-01 ~ 02-02 |
| FRA / NED | 06-10 ~ 09-01 | 01-01 ~ 02-02 |
| POR | 07-01 ~ 09-01 | 01-02 ~ 02-02 |
| TUR | 06-20 ~ 09-12 | 01-10 ~ 02-08 |
| CHN | 06-20 ~ 07-31 | 01-01 ~ 02-28 |
| default | 06-01 ~ 09-01 | 01-01 ~ 02-01 |

- 状态：`HISTORICAL / OPEN / UPCOMING / UNKNOWN`，相对**可信游戏日期**判断；
- 游戏日期不可信时窗口日期保持 NULL，状态 UNKNOWN；
- 修正推导错误：例如游戏日期 2026-10-01 时，最近一个**已结束**冬窗是 2026-01 ~ 2026-02，
  而不是尚未开始的 2027 年冬窗；
- 未匹配国家/联赛时明确标记 `default_reference`，不冒充官方公告。

## 4. P0-3 预算判断

`budget_affordability.assess_affordability`

| 状态 | 条件 |
| --- | --- |
| `UNKNOWN_BUDGET` | 没有转会预算也没有工资预算 |
| `UNKNOWN_CURRENCY` | 交易币种与预算币种不同且无可靠汇率 |
| `INSUFFICIENT_EVIDENCE` | 转会费与工资都未知 |
| `TRANSFER_FEE_UNAFFORDABLE` | 固定+确定分期超过可用转会预算 |
| `WAGE_UNAFFORDABLE` | 已有工资承诺 + 球员工资超过工资预算 |
| `BOTH_UNAFFORDABLE` | 两者都超 |
| `CONDITIONAL` | 固定部分可负担，但工资证据缺失或条件性/潜在条款会超出剩余预算 |
| `AFFORDABLE` | 转会预算与工资预算都满足，且潜在条款不超剩余预算 |

`OVER_BUDGET` 保留为 `TRANSFER_FEE_UNAFFORDABLE` 的兼容别名。工资与转会费使用同一周期
（赛季/年薪），本模块不做周薪/月薪换算。

## 5. P0-4 证据驱动报价结构

`proposal_optimizer._structure_evidence`

- 指标：分期比例、附加奖金比例、二转分成比例、租借比例、租借费/转会费比例、工资承担比例；
- 样本 ≥ 8 才算 `OBSERVED`，否则该指标退回默认模板并标记 `DEFAULT_TEMPLATE`；
- 方案级 `structure_basis`：`OBSERVED / MIXED / DEFAULT_TEMPLATE`；
- 置信度：`DERIVED / INFERRED / LOW_CONFIDENCE`，不提供虚假成交概率；
- 输出三档：A 低风险（租借+选项）、B 平衡（分期/永久）、C 高竞争力（租借+强制买断）。

## 6. P0-6 无人值守调度中心

`backend/app/services/collection_scheduler.py`

- 新存档 / 从未学习 → `MARKET_INIT`；
- 超过 `collection_scheduler_interval_minutes`（默认 180）→ `MARKET_INIT` 增量重算；
- 上次学习后有新交易入库 → `TRANSFER_LEARNING`；
- 同一存档同一锁键复用现有任务；
- 只排队，执行/重试/取消仍由 `background_scan` 有界线程池负责。

配置：

```text
SCOUTMIND_COLLECTION_SCHEDULER_ENABLED=1        # 默认 0
SCOUTMIND_COLLECTION_SCHEDULER_INTERVAL_MINUTES=180
SCOUTMIND_COLLECTION_SCHEDULER_TICK_SECONDS=60
```

API：`GET /api/v1/collection/scheduler/status`、`POST /api/v1/collection/scheduler/run`。

## 7. CI 质量门禁

`.github/workflows/ci.yml`

- 触发：`push(main, codex/**)`、`pull_request(main)`、`merge_group`；
- 新增 `Quality Gate (required)`，依赖 backend / security / dotnet / frontend /
  postgres-migrations / playwright；
- 任一 Job 为 `failure / cancelled / skipped` 都会让门禁失败；
- 合并队列运行不会被新的 PR 推送取消。

仍需仓库管理员在 **Settings → Branches / Rulesets** 中把 `Quality Gate (required)` 设为
required status check，并启用 Merge Queue；这一步无法由代码完成。

## 8. 测试

`backend/tests/test_v446_integrity.py` 覆盖：覆盖分层、状态机、初始化不为 COMPLETED、
国家窗口策略与历史/开放/未来、工资预算独立判断、证据驱动结构比例、调度排队与去重、API。

本地验证记录（2026-12-01）：

- 后端全量 `pytest -q`：通过（0 failed，4 skipped）；
- 前端 `playwright test` 全量：**158 passed**；
- 首次 PR CI 中 Playwright 的 `governance.spec.ts:42` 在 windows-latest 冷启动 Vite 时
  5 秒内未渲染标题而失败（同一提交本地全量 158/158 通过，且本 PR 未修改前端），
  属于基础设施抖动；不以「重跑碰运气」代替修复，后续以新 SHA 的完整 CI 结果为准。


## 9. 未完成 / 未验证（如实记录）

| 项目 | 状态 |
| --- | --- |
| Deal Table 真实历史交易 | `BLOCKED`（上游 `LAYOUT_UNSUPPORTED`） |
| FM27 存档只读解析 | `BLOCKED`（结构未完成字段级验证） |
| 游戏界面 OCR 采集 | `NOT_IMPLEMENTED` |
| 真实 FM27 验收（≥2 国家 / 2 联赛 / 多页） | `NOT_RUN` |
| 100k 合成数据性能压测 | `NOT_RUN` |
| 1h / 4h / 8h 长稳定性 | `NOT_RUN` |
| Premium Light UI 全面改版 | `NOT_IMPLEMENTED` |
| 真实汇率 Provider | `NOT_IMPLEMENTED` |
| Branch Protection / Merge Queue 实际启用 | 需管理员配置 |
