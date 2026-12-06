# V6.3 币种与条款报告

## 币种

- 存档不声明逐笔交易原始币种字段。
- V6.3 采用**存档基础货币**口径：英格兰存档 = GBP。
- 原始金额与币种原样保存，用户切换显示货币只改展示层，不改原始金额（沿用 V4.5.4 货币系统）。
- 逐笔原始币种：`PARTIAL`（无法从存档字段确认时标记 `UNKNOWN`，不凭 `£/€/$` 猜测）。

## 条款（当前窗口）

沿用 V6.1/V4.5.3-R1 条款解析：基础费、分期、出场/国际出场附加、二转分成、租借月费等，
仅在原始数据真实存在时写入；缺失为 `NULL`，`terms_status` 区分
`NOT_STORED / CONFIRMED_NONE / READ_COMPLETE / PARTIAL / INACCESSIBLE`。

## 条款（历史已结束窗口）

`BLOCKED_BY_SOURCE`：存档不持久化历史条款，不可恢复，不伪造。

## 已知限制

- 未知金额绝不写 0（免费转会真实 0 与未知 NULL 严格区分）。
- 聚合口径（俱乐部月度净额）保存于 `club_transfer_amount_months`，`granularity=AGGREGATE`，
  不冒充逐笔成交价。
