# LIFECYCLE CLAUSE CAPTURE — 全生命周期费用与条款捕获

代码：`backend/app/services/transfer_ledger/extractor.py`
（`_clauses_for_row()` 供所有生命周期共用）。
证据：`docs/v6.5.1/evidence/*_v651.json`。

## 1. 捕获范围

`kind=2`（永久转会）与 `kind=3`（租借）的**每一行**都执行：

交易身份解析 → 费用状态判定 → 原始条款块读取 → 条款结构解析 → 原始状态保存 → 原始证据保存。

不再只有 `COMPLETED` 才解析条款。

## 2. 真实生命周期计数

| 生命周期 | 布莱顿 | 埃弗顿 |
|---|---:|---:|
| COMPLETED | 3,171 | 11,706 |
| NEGOTIATING（状态 0） | 91 | 140 |
| CANCELLED（状态 15） | 2,205 | 5,600 |
| REJECTED（状态 16） | 19 | 25 |
| UNKNOWN（未校准状态） | 364 | 706 |
| AGREED（状态 5） | 0 | 0（本档未见） |
| PENDING（状态 19） | 77 | 73（计入 COMPLETED 之外的待生效） |

> `NEGOTIATING=91`（布莱顿）中 77 条为状态 19 的 PENDING 映射，14 条为状态 0；
> 状态映射逻辑见 `raw_transfer_ledger.STATUS_MAP`。

## 3. 状态语义证据等级

| 状态码 | 生命周期 | 证据 | 等级 |
|---|---|---|---|
| 20 | COMPLETED | 多档真实样本：球员已在买方、日期早于游戏日期 | VERIFIED |
| 19 | PENDING → NEGOTIATING | 日期在未来、球员尚未在买方 | PARTIALLY_VERIFIED |
| 15 | CANCELLED | 球员未在买方且日期已过；行内金额保留 | PARTIALLY_VERIFIED |
| 16 | REJECTED | 样本过少 | PARTIALLY_VERIFIED |
| 0 | NEGOTIATING | fmsave `TransferOfferStatus.SUBMITTED=0` | PARTIALLY_VERIFIED |
| 5 | AGREED | fmsave `Contract=5`，本档 0 条 | PARTIALLY_VERIFIED |
| 2/3/8/10/1/18 | UNKNOWN | 未校准，仅保存原值 | UNKNOWN |

**没有**因为 fmsave 文档存在枚举就把真实记录全部标 VERIFIED。

## 4. 条款覆盖（所有生命周期）

| 条款类型 | 布莱顿 | 埃弗顿 |
|---|---:|---:|
| APPEARANCE_FEE | 99 | 750 |
| INTERNATIONAL_APPEARANCE_FEE | 24 | 137 |
| INSTALLMENT | 54 | 393 |
| SELL_ON_PROFIT_PERCENT | 29 | 210 |
| LOAN_MONTHLY_FEE | 36 | 252 |
| EXTRA_BONUS（未校准） | 30 | 117 |
| 条款总计 | 272 | 1,859 |
| 条款块存在 | 272 | 1,986 |
| 行内无条款块 `NOT_STORED` | 3,104 | 10,673 |

`NOT_STORED` **不等于没有条款**，只表示该行没有可定位的条款块。

## 5. 生命周期版本历史

- 原始观测 `observation_key = sha256(source_type|source_record_id|status|payload_hash)`；
  同一笔交易状态变化 → 新快照，旧状态与旧条款不覆盖。
- 每份快照都带原始行字节与条款块，报价变化（如 5,000,000 → 7,000,000）会形成两条独立证据。
- 测试用例（合成）：`test_v65_ultimate_transfer_forensics.py` 验证报价快照与状态映射。

> 真实存档中未捕获到“同一交易金额变化”的实例，因此不宣称已用真实数据验证金额演变。
