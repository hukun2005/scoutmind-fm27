# 转会条款结构报告（TRANSFER_CLAUSE_SCHEMA_REPORT）

## 1. 条款块位置

仅 kind=2（永久转会）行包含已验证条款块：

```
row → _transfer_terms_flag_at(row)
        ↓ flag=0：无条款块（NOT_STORED，不能断言“没有条款”）
        ↓ flag=01 02：可选条款列表
           ├ 分期列表（每条 4 字节：kind, fee, months, interval）
           ├ 联赛出场费（每条 3 字节：kind, fee, appearances）
           ├ 国家队出场费（每条 3 字节：kind, fee, appearances）
           └ 二转利润百分比（行尾 -23 处两字节）
```

租借行（kind=3）条款结构不同，本版本**未验证**，标记 `INACCESSIBLE`。

## 2. 条款字段映射

| 条款类型 | 写入表 | 字段 | 证据 |
|---|---|---|---|
| 分期 | `transfer_clauses` + `transfer_payment_installments` | amount（原始值）、期数、间隔月数 | 真实样本可读，金额语义 PARTIALLY |
| 联赛出场费 | `transfer_clauses` | amount、trigger_condition（阈值次数） | VERIFIED |
| 国家队出场费 | `transfer_clauses` | amount、trigger_condition（阈值次数） | VERIFIED |
| 二转利润分成 | `transfer_clauses` | percentage | VERIFIED |
| 固定转会费 | `transfer_history.base_fee` | 原始金额 | 数值可读，币种/单位 UNKNOWN |
| 租借费/工资承担 | — | — | UNAVAILABLE（结构未验证） |
| 强制/可选买断 | — | — | UNAVAILABLE（未定位字段） |
| 条款触发/支付 | `transfer_clause_outcomes` | — | UNAVAILABLE（存档无记录） |

## 3. 真实样本（可直接复核）

### 3.1 含出场条款的永久转会

- 球员：Charlie Cresswell（uid `29217857`）
- 图卢兹 → 雷恩，2024-11-30，base_fee `19,328,218`
- 条款：
  - 联赛出场 25 次：`429,515`
  - 联赛出场 50 次：`429,515`
  - 联赛出场 80 次：`859,031`
  - 国家队出场 1 次：`429,515`
  - 国家队出场 10 次：`429,515`

### 3.2 分期样本与语义限制

- 球员：Omar Marmoush（uid `91205956`）
- 曼城 → 热刺，2025-01-01，base_fee `20,000,000`
- 分期原始值：金额 `30,000,000`，3 期，每 12 个月一期

**关键发现**：分期原始金额（30,000,000）大于基础转会费（20,000,000）。
因此“原始值是总额还是每期金额”无法确定。

处理方式：

- `transfer_clauses.amount` 保存原始值；
- `verification_status = PARTIALLY_VERIFIED`；
- `transfer_payment_installments` 逐期记录只保存期数/间隔，
  `amount = NULL`、`due_date = NULL`、`schedule_basis = UNVERIFIED_SEMANTICS`；
- **禁止**用除法编造每期金额。

## 4. 数量

| 项 | 数量 |
|---|---|
| 条款块完整解析的交易 | 667 |
| 条款块存在但为空 | 123 |
| 条款块缺失（NOT_STORED） | 10,201 |
| 租借条款不可访问 | 788 |
| 条款总数 | 1,232 |
| 出场费条款 | 534 |
| 二转分成条款 | 216 |
| 分期条款 | 382 |
| 国家队出场条款 | 100 |
| 逐期记录（含期数，无金额） | 1,042 |

## 5. 与合同续约的隔离

`transfer_clauses` 只由 `transfer_man` 行生成。
fmsave `Contract.clauses`（工资、忠诚奖金、经纪费、合同期）**不会**写入转会条款表，
避免把续约条款误当转会条款。
