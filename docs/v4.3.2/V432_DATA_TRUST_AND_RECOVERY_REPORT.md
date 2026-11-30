# V4.3.2 数据可信与自动修复报告

## 1. 结论

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| 8 状态可信度词表 | PASS | Verified/Observed/Calculated/Estimated/Inferred/Unknown/Conflict/Stale |
| 旧 7 状态兼容 | PASS | 旧字段保留为 `legacy_state` |
| 冲突显式化 | PASS | `ca > pa` 等一致性异常 → `conflict`，不自动改 |
| 诊断 stale | PASS | 诊断基线过期 → `stale` |
| 自动修复审计表 | PASS | `data_repair_records`，含原始值/修复值/规则/来源/时间/回滚 |
| 回滚保护 | PASS | 当前值已被再次修改时拒绝回滚 |
| 窄范围修复 | PASS | 仅首尾空白、空字符串归一；空姓名直接阻断 |

## 2. 8 状态映射

| V2 状态 | 含义 | 旧状态映射 |
| --- | --- | --- |
| verified | 权威来源且通过校验 | verified |
| observed | 直接观测，未交叉校验 | （本轮由诊断/来源补充） |
| calculated | 确定性计算，可复现 | computed |
| estimated | 有限样本/模型估算 | estimated |
| inferred | 规则推断，缺直接字段 | rule |
| unknown | 缺失或不足 | missing / insufficient / unavailable |
| conflict | 多来源矛盾 | anomaly |
| stale | 曾可信但已落后 | 诊断基线过期、身份 CHANGED |

API：`GET /api/v1/data-quality/trust-v2`。每个 metric 保留原 `state`，新增 `state_v2` 与 `legacy_state`。

总体状态取最严重项；`conflicts` 单独列出，前端必须显式展示冲突而不是「已验证」。

## 3. 自动修复边界

允许自动修复：

- 姓名/俱乐部名称首尾空白（`trim_text`）；
- 位置字段空字符串归一为 NULL（`empty_to_null`）。

禁止自动修复（只报告）：

- 姓名为空或无法确定真值（`blocked_empty_name`）；
- 身份冲突（同名不同人 / 同人不同名）；
- 金额、身价、合同到期日不确定；
- 俱乐部归属不确定；
- 伤病/停赛缺失。

说明：`players` 是跨存档稳定身份，姓名归一为全局格式修复，不改变姓名内容与身份匹配。导入引擎已有的 `data_repair_audits`（按 import_job/row 维度）保持不变；本表补充「导入后人工/外部写入」场景的可回滚审计，两者职责不同。

## 4. API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/data-quality/trust-v2` | 8 状态可信度 |
| GET | `/data-quality/repairs/preview` | 修复预览（dry-run） |
| POST | `/data-quality/repairs/apply` | `{candidate_ids?: string[]}`；默认应用全部可修复项 |
| GET | `/data-quality/repairs/history` | 审计历史 |
| POST | `/data-quality/repairs/{id}/revert` | 单条回滚 |

## 5. 测试

新增 `backend/tests/test_v432_data_trust.py`（5 通过 / 1 跳过）：

1. 8 状态词表与 metric 映射完整。
2. `ca > pa` → `conflict`，总体状态 conflict。
3. 预览 → 应用 → 历史 → 回滚全链路。
4. 修复后数据被再次修改 → 回滚拒绝（防覆盖）。
5. 空姓名被阻断，不会被自动修复。
6. 空姓名导入被引擎跳过（SKIP，记录原因）。

## 6. 未完成 / BLOCKED

- 真实 FM27 脏数据样本：BLOCKED（无真实环境）。
- 冲突自动合并：不做，避免错误覆盖；必须人工审核。
- 跨表引用修复（如转会指向不存在球员）：只报告，不自动删除。
