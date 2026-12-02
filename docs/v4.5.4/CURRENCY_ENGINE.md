# V4.5.4 全球统一货币系统（Currency Engine）

## 1. 三种货币概念严格分离

| 概念 | 存储位置 | 是否可变 | 用途 |
| --- | --- | --- | --- |
| 原始货币 | `transfer_history.currency` / `currency_original`、条款 `currency` | **永不变** | 展示原币种金额、审计 |
| 用户显示货币 | `currency_display_preferences.display_currency` + 前端本地缓存 | 随时切换 | 全站展示，不写回数据库 |
| AI 标准化货币 | `currency_conversions`（target=EUR） | 可重算、可追溯 | 学习、跨币种比较 |

`currency_conversions` 保存原始金额、原始币种、换算金额、汇率、汇率日期、汇率来源、
快照 id、状态与可信度；换算失败也保留一行并标记 `RATE_UNAVAILABLE`，避免“没记录”被当成“没有金额”。

## 2. 支持的币种

EUR、GBP、USD、CNY、JPY、KRW、BRL、ARS、TRY、CHF、SEK、NOK、DKK、PLN、MXN、CAD、AUD、INR。
基准币种固定为 EUR，仅用于归一化，**不代表任何存档的默认币种**。

后端：`app/services/currency/constants.py`；前端：`src/utils/currency.ts`（两份清单由测试一致性守卫）。

## 3. 汇率引擎

- 快照表 `currency_rate_snapshots(base_currency, effective_date, source, rates_json)`，
  汇率以十进制字符串保存，读取端使用 `Decimal`。
- 历史交易取 `effective_date <= 交易日期` 的最近快照；**没有历史快照就不换算**，
  绝不使用今日汇率回填。
- 在线来源 `open.er-api.com`（只提供最新汇率，按日累积为历史快照）；离线打包真实快照
  `2026-11-29`，来源标记 `bundled_snapshot`。
- 超过 7 天标记 `stale=true`，仍可离线使用并提示。
- 支持交叉换算（USD→CNY、GBP→EUR）：先折回 EUR，再换到目标币种，全部 Decimal 运算。

## 4. 存档货币自动识别

`app/services/currency/detection.py`：

证据权重：`transfer.currency` / `currency_original`（1.0）> 真实预算快照（1.0）>
结构化条款币种（0.8）> 原始记录货币符号（0.5，**不参与判定**，只记录）。

状态：

- `CONFIRMED`：单一币种、占比 ≥ 90%、强证据 ≥ 3；
- `DETECTED`：多数币种但样本/纯度不足；
- `CONFLICT`：多币种均显著，`currency = null`，禁止跨币种比较；
- `UNKNOWN`：无强证据（包括“只有货币符号”的情况）。

识别结果与证据写入 `save_currency_profiles`；每次检测覆盖证据但保留时间和规则说明。

## 5. API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/currency/config` | 基准币种、支持列表、显示偏好、汇率状态 |
| GET | `/api/v1/currency/rates` | 当前快照摘要（可用性/来源/过期/缺失） |
| POST | `/api/v1/currency/rates/refresh` | 在线刷新；失败 502 并返回缓存摘要 |
| POST | `/api/v1/currency/rates/manual` | 手动汇率（来源 manual，可审计） |
| GET/PUT | `/api/v1/currency/preference` | 全局显示币种 |
| GET | `/api/v1/currency/convert` | 单笔换算（支持 `on_date` 历史汇率） |
| GET | `/api/v1/currency/save-currency` | 存档货币识别结果与证据 |
| POST | `/api/v1/currency/save-currency/detect` | 重新识别 |
| GET | `/api/v1/currency/coverage` | 货币覆盖范围与未换算统计 |
| GET | `/api/v1/currency/conversions` | 归一化记录（可追溯） |
| GET | `/api/v1/currency/compatibility` | PR #57 账本适配能力 |

## 6. 前端全局集成

- 顶栏新增全局币种选择器（`data-testid="global-currency-select"`），只需设置一次；
- 应用启动时 `hydrateCurrencyFromBackend()` 拉取后端汇率与偏好，失败保留打包快照；
- 所有金额仍通过 `utils/format` → `utils/currency` 同一套函数，禁止页面自行换算；
- 转会列表使用后端 `currency_trace`（按交易日期汇率）显示“原始金额 ≈ 显示金额”，
  悬停显示汇率、日期与来源；汇率过期单独提示；
- 切换币种只改显示，不重新导入存档、不重新学习、不修改原始金额。

## 7. 覆盖的金额字段

球员身价、球员估值、转会费、俱乐部预算、报价、工资、租借费、买断费、强制/可选买断、
二次转会分成、出场费用、分期付款、其他附加条款。`/currency/coverage` 返回字段清单与
当前存档的换算统计。
