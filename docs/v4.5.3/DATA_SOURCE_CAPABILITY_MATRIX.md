# V4.5.3 数据源能力矩阵（真实实测）

- 生成日期：2026-12-02
- 实测对象：本机真实 FM27 存档（Build `27.1.0+2505117`，游戏内日期 `2027-08-24`，中文界面）
- 实测方式：只读快照 + `fmsave 0.17.0`，脚本 [`scripts/v453_capability_probe.py`](../../scripts/v453_capability_probe.py)
- 证据 JSON：`artifacts/v4.5.3/real-save/capability_probe.json`（含存档哈希与原始计数，已被 `.gitignore` 排除）
- 合成数据：**无**。本文件所有数字都来自真实存档读取。

## 1. 规模基线（真实）

| 指标 | 实测值 |
|---|---:|
| 俱乐部表（`clubs`） | 32,452 |
| 球员表（`players`） | 79,535 |
| 合同表（`contracts`） | 75,810 |
| 有合同链的球员 | 72,647 |
| 合同链记录 | 83,981 |
| 合同链中出现过的不同俱乐部 | 6,623 |
| 合同链俱乐部变更（全历史） | 4,547 |
| 最近 400 天内俱乐部变更 | 3,910（涉及 2,265 名球员、1,510 家目的俱乐部） |
| 活跃转会报价（`transfer_offers`） | 0 |
| 租借报价（`loan_offers`） | 0 |
| 转会窗口（`transfer_windows`） | 54 |
| 执教俱乐部 UID | 649 |

## 2. 能力矩阵

| 数据源 | 球员 | 俱乐部 | 全球历史交易 | 实时交易变化 | 交易金额 |
|---|---|---|---|---|---|
| fmsave（存档快照） | VERIFIED | VERIFIED | **PARTIALLY_VERIFIED** | PARTIALLY_VERIFIED | **PARTIALLY_VERIFIED** |
| FMSuperScout（内存 dump） | UNVERIFIED | UNVERIFIED | UNSUPPORTED | UNSUPPORTED | UNSUPPORTED |
| FM27 实时内存（live-reader） | UNVERIFIED | UNVERIFIED | **BLOCKED** | UNVERIFIED | UNSUPPORTED |
| 游戏页面采集（V4.5.2 OCR，兼容保留） | PARTIALLY_VERIFIED | PARTIALLY_VERIFIED | UNVERIFIED | UNVERIFIED | PARTIALLY_VERIFIED |

### 2.0 V4.5.3-R1 更正

V4.5.3 曾把 fmsave 的“全球历史交易”标为 BLOCKED，理由是其 `transfer_offers` reader
只返回执教俱乐部。R1 的原始分区取证推翻了这一结论：

- `transfer_man` 分区是**全局**的：真实存档 21,608 行，逐行遍历 0 错误；
- 永久/租借、买卖双方 team id、交易日期、费用原始值、条款块均可读；
- 但它是**滚动窗口**（主要为当前 2027 赛季），不保存多年完整历史；
- 联赛名称与币种不可解析，条款触发/支付结果不存在。

因此更新为：全球历史交易 = PARTIALLY_VERIFIED，交易金额 = PARTIALLY_VERIFIED。
详见 [FORENSIC_DATA_SOURCE_REPORT](FORENSIC_DATA_SOURCE_REPORT.md)。

### 2.1 判定依据

- **fmsave / 球员与俱乐部 = VERIFIED**：真实存档读到 79,535 名球员、32,452 家俱乐部，UID 完整，跨表名称一致。
- **fmsave / 全球历史交易 = BLOCKED**：
  - 存档里有全球**注册链**（合同链）但**没有**交易记录表；
  - 链记录只提供 `club_uid / start / end / wage / has_terms`，没有交易类型（永久/租借/自由）、没有转会费、没有独立交易证据；
  - 因此不能把“俱乐部变化”升级为“已完成转会”。按任务书规则，这条能力只能标 BLOCKED。
- **fmsave / 实时交易变化 = PARTIALLY_VERIFIED**：
  - `transfer_offers` 只覆盖**涉及执教俱乐部**的活跃报价（fmsave 文档与实测一致：本存档为 0 条）；
  - 其他俱乐部的报价不存在于该 reader，全球实时报价不可得；
  - 合同链变化只在**游戏存档时**落盘，属于“存档驱动”的准实时，不是逐秒实时。
- **fmsave / 交易金额 = UNSUPPORTED**：存档不保存历史成交金额；`transfer_offers.fee` 只对活跃报价有效，且是“unconfirmed”字段。
- **FMSuperScout = UNVERIFIED**：仓库集成与解析代码存在，但本轮没有可用 dump 与真实存档逐字段对照，因此不声称已验证；其上游能力也不包含全球交易历史。
- **FM27 内存 = UNVERIFIED（球员/俱乐部）/ BLOCKED（交易）**：本轮没有重新运行 live-reader 与真实存档逐字段对照，
  因此球员/俱乐部能力不声称已验证；代码中也没有全局交易对象，交易与金额均无可验证来源。
- **游戏页面采集 = 兼容保留**：V4.5.2 的单俱乐部页面证据仍可作为“独立交易证据”来源，但它不是本版本常规采集路径，且需要用户配合翻页，因此不能作为主数据源。

## 3. 数据源能力声明（代码内）

代码内置声明位于 [`backend/app/services/passive_transfer/sources.py`](../../backend/app/services/passive_transfer/sources.py) 的 `SOURCE_CAPABILITIES`，
`GET /api/v1/background-sync/capabilities` 直接返回同一份声明，避免文档与运行时不一致。

## 4. 结论

1. **可以**在用户正常游戏时被动读取：全球球员、全球俱乐部目录、全球注册链变化（含日期）、执教俱乐部的活跃报价。
2. **不能**被动读取：全球已完成转会记录、全球历史转会费、全球交易类型、全球交易条款。
3. 因此 V4.5.3 的“全球已完成交易 + 金额”维度为 **BLOCKED**，不是 READY；
   后台同步引擎、事件状态机、去重、存档隔离与 AI 学习闭环按“可读取部分”实现并验收。
