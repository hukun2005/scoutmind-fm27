# V4.3.3 数据质量与可信度报告

日期：2026-11-30  
状态：**规则 / 8 状态 / 修复审计链路 = PASS（自动化）**；**真实存档的转会与中文覆盖 = BLOCKED / PARTIAL（见对应报告）**。

## 1. 统一 8 状态

端点 `GET /data-quality/trust-v2`（[`routes_quality.py L180`](file:///C:/Users/hukun/Desktop/FM27/backend/app/api/routes_quality.py#L180)）输出：

`VERIFIED / OBSERVED / CALCULATED / ESTIMATED / INFERRED / UNKNOWN / CONFLICT / STALE`

- 字段级 `evidence_status` 与聚合 `trust` 共享同一映射；
- 旧 `trust` 端点保留，避免破坏既有前端；
- 测试：`test_v432_context_and_fencing.py::test_trust_v2_states_are_within_eight_state_contract`。

## 2. 缺失值规则（不补 0）

| 字段 | 缺失表现 | 证据 |
| --- | --- | --- |
| CA / PA | `null` + `data_confidence` 降低 | `test_v432_*` 七维测试 |
| 身价 / 工资 | `null`，不参与财务求和 | `test_recruitment_needs_*` |
| 合同 | `unknown`，不生成“即将到期” | `renewal` 测试 |
| 转会金额 | `NULL`，不显示为 0 | `test_agreed_transfer_is_not_counted_as_completed` |
| 俱乐部 | 无俱乐部时返回 unavailable | `test_brief_without_club_reports_unknown_not_zero` |

## 3. 自动修复审计

| 能力 | 端点 | 说明 |
| --- | --- | --- |
| 可修复项预览 | `GET /data-quality/repairs/preview` | 只列格式类（如空格、大小写）问题 |
| 应用修复 | `POST /data-quality/repairs/apply` | 写 `data_repair_records`，记录旧值/新值/规则 |
| 修复历史 | `GET /data-quality/repairs/history` | 按批次查看 |
| 单条回滚 | `POST /data-quality/repairs/{id}/revert` | 恢复旧值并标记回滚 |
| 俱乐部关联修复 | `POST /transfer-director/club-links/repair` | 仅使用可验证 UID，不按姓名猜 |

自动化：`test_v432_*::test_repair_apply_writes_audit_and_can_be_reverted`。

## 4. 同日重复与 Canonical

- `POST /data-quality/canonical/scan` 评估同一球员同日多次观测的重复/冲突，生成 canonical 决策；
- 人工审核队列 `GET /data-quality/canonical/review-queue` 与人工决策 `POST /data-quality/canonical/{id}/decision`；
- 所有决策保留历史 `GET /data-quality/canonical/{id}/history`。

## 5. 本轮修复的数据一致性问题

- 任务终止状态与报告非原子 → 已修复（TD-433-02）；避免“已完成但报告为空”被前端当成数据缺失。
- 已达成转会在上游被丢弃 → 已接入 pending（TD-433-03 的 PARTIAL 部分）；不进入历史支出。

## 6. 真实存档质量观察

| 项目 | 埃弗顿 save 2 | 北京国安 save 3 |
| --- | --- | --- |
| 球员实例 | 74,507 | 18,614 |
| 经理 | kun hu（VERIFIED，需手动指定本队） | UNAVAILABLE（占位符） |
| 历史转会 | 0 | 0 |
| 中文姓名（旧库） | 0 | 0 |
| 中文姓名（本轮重建后） | 见中文姓名报告 | 见中文姓名报告 |

## 7. 结论

- 可信度状态与修复审计已形成闭环，且所有修复可回滚；
- 历史转会缺失不会被伪装成 0 或估算值；
- 中文姓名覆盖率以重建后的真实统计为准，不使用 AI 翻译补齐。
