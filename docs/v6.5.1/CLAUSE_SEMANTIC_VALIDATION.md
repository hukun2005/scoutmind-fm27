# CLAUSE SEMANTIC VALIDATION — 条款语义校准

代码：`backend/app/services/fm27_transfer_forensics/transfer_clause_discovery.py`
EXPAND：`expand_installments()`。

## 1. 逐类型结论

| 条款 | 真实样本（布/埃） | 已确认 | 未确认 | 状态 |
|---|---:|---|---|---|
| APPEARANCE_FEE | 99 / 750 | 金额 + 出场次数阈值结构可读 | 是否含“联赛/杯赛”细分未校准 | VERIFIED（结构） |
| INTERNATIONAL_APPEARANCE_FEE | 24 / 137 | 金额 + 国家队出场次数 | 赛事级别未校准 | VERIFIED（结构） |
| INSTALLMENT | 54 / 393 | 金额、期数、间隔月数整体可读 | **总额 vs 每期金额未确认** | PARTIALLY_VERIFIED |
| SELL_ON_PROFIT_PERCENT | 29 / 210 | 0–100 百分比 | 计算基数未确认 | VERIFIED（比例） |
| LOAN_MONTHLY_FEE | 36 / 252 | schema 36 的出场/未出场月费 | 游戏界面未逐笔复核 | PARTIALLY_VERIFIED |
| EXTRA_BONUS | 30 / 117 | 原值（tag+金额+阈值） | 触发条件语义未校准 | UNVERIFIED |

## 2. 分期付款（严格按任务书 §4.1）

- 代码只保留“金额 / 期数 / 间隔”整体原值，`raw_value` 保留原始十六进制。
- `expand_installments()` 生成的逐期记录：
  - `amount = NULL`
  - `due_date = NULL`
  - `status = UNKNOWN`
  - `schedule_basis = UNVERIFIED_SEMANTICS`
- **没有**用“总金额 ÷ 期数”伪造每期金额。
- 真实样本中存在“分期总额大于基础转会费”的记录，进一步说明总额语义未验证。

## 3. 附加奖励（§4.2）

- 只保存金额与阈值原值，不按字段形态命名“进球奖金/欧战奖金”。
- `EXTRA_BONUS` 全部为 `UNVERIFIED`，不进入高可信条款学习。

## 4. 买断与租借（§4.3）

- `loan_future_terms` 保存 31 字节原始块，**未**断言强制/可选买断。
- 未验证的买断金额保持 `UNKNOWN`；不生成买断记录。
- 租借月费来自 schema 36 已知布局，保持 `PARTIALLY_VERIFIED`。

## 5. 本版新增的严格性修正

条款解析现在**限制在本行字节内**（`transfer_record_discovery.walk_transfer_rows`）。
修正前有 9 / 51 行会越界读入下一行字节，产生看似完整但实为跨行的条款。
修正后：

- 跨行行标记 `PARTIAL`，原始字节仍完整保存；
- 首次解析与重解析 100% 一致（`LOSSLESS_EVIDENCE_REPORT.md`）。

## 6. 结论

- 已校准：出场/国家队出场结构、二转分成比例。
- 部分校准：分期总额、租借月费。
- 未校准：EXTRA_BONUS、买断条件。
- 未校准字段一律保留原值，不进入高可信训练；不会为了“更完整”而编造语义。
