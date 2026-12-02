# 存档转会结构报告（SAVE_TRANSFER_SCHEMA_REPORT）

## 1. 分区定位

| 项 | 实测值 |
|---|---|
| 分区名 | `transfer_man` |
| 分区头 tag | `03 01 74 61 64 2e`（`\x03\x01tad.`，6 字节） |
| schema u16 @6 | `36` |
| 主列表行数 u32 @9 | `21,608` |
| 行起点 | `13` |
| 解压后大小 | 11,026,043 字节 |
| 行遍历错误 | 0 |
| 分区 SHA256 | 见 `artifacts/v4.5.3-r1/ledger_acceptance.json` → `forensics.scanner[0].sha256` |

## 2. 字段偏移（仅对 kind=2/3 行）

| 字段 | 偏移 | 类型 | 说明 |
|---|---|---|---|
| kind | +0 | u8 | 行类型 |
| 行标记 | +1 | 2 字节 | 必须为 `14 00` |
| person_selector | +3 | u32 | 球员选择子（不是 UID） |
| buyer_team | +7 | u32 | 买方 team id |
| registration_team | +11 | u32 | 注册球队 |
| fee | +15 | u32 | 费用原始值（单位/币种未知） |
| ordinal | +21 | u32 | 行序号（与遍历序号一致） |
| status | +29 | u8 | 状态码 |
| transfer_date | +60 | 日期 | 交易日期 |
| seller_team | +69 | u32 | 卖方 team id（`0xFFFFFFFF`=无） |
| submitted_date | +75 | 日期 | 报价日期 |

偏移与 fmsave 0.17.0 `readers/transfer_offers.py` 一致，并在本机真实存档上逐行验证（0 错误）。

## 3. 行边界

复用 fmsave 已验证的行边界逻辑：

- kind=2：`_transfer_terms_flag_at` → `_terms_end`（含可选条款列表、扩展条款列表）；
- kind=3：`_counted_items_end(+195,31)` → `_extended_terms_end` → `_terms_end`；
- kind=9：`_list_row_end`；
- 其他：固定宽度 `{4:118, 7:118, 8:120, 10:123}`。

样本行中 `ordinal` 字段与遍历序号一致，未发现错位（全量校验未逐一断言）。

## 4. 版本闸门

`app/services/fm27_transfer_forensics/schema_registry.py`：

- 支持 schema：`{35, 36}`；schema 35 尚无真实样本 → 拒绝写入事实库；
- build `27.1.0+2505117` + schema 36 → `VERIFIED_BY_LOCAL_EVIDENCE`；
- 其他 build/schema 组合 → 抛 `SchemaGateError`，账本同步返回 `BLOCKED`，不写库。

字段偏移与 build、schema、验证状态一起登记，禁止跨版本复用。

## 5. 未解析/未知字段

- kind=4/9/10 行的球员/俱乐部字段**未验证**，因此不读取语义字段，只统计行数；
- 币种与金额单位未声明；
- 分期“总额 vs 每期”语义未验证；
- 条款触发/支付结果字段未定位。

以上字段一律保持 NULL 或原始值，不推断。

## 6. 复现

```powershell
backend\.venv\Scripts\python.exe scripts\v453r1_ledger_acceptance.py --save "<存档路径>"
```

输出 `artifacts/v4.5.3-r1/ledger_acceptance.json`，其中 `forensics.structure` 即本报告数据。
