# V4.4.0 全球历史转会采集

## 目标

新存档首次启动时，读取**最近一个夏窗 + 最近一个冬窗**的真实交易，形成初始市场知识。
全球范围是硬性要求；无法覆盖时必须展示真实覆盖与原因。

## 采集路线与真实状态

| 路线 | 实现 | 状态 | 说明 |
|---|---|---|---|
| A. 游戏界面采集（OCR） | 未实现 | **UNSUPPORTED** | 无转会历史页面 OCR 管道；禁止用整屏日期/猜测金额 |
| B. FM27 存档解析 | 未实现字段级验证 | **BLOCKED** | 容器/压缩/交易结构未验证，不进入生产 |
| C. LiveReader / Deal Table | 已复用现有 Reader | **BLOCKED** | `LAYOUT_UNSUPPORTED`，身份匹配 0 |
| D. CSV / JSON 导入 | `ingestion/transfer_history.py` | **AVAILABLE** | 现有导入保留，作为真实可用来源与兜底 |

## 统一接口

`app/services/market_initialization.py`

- `source_capabilities()`：返回四种来源的能力与原因。
- `initialize_market(session, save_id, resume, cancel_cb, progress_cb)`：幂等、可恢复的初始化入口。
- `market_learning_status(session, save_id)`：前端状态（已发现/已采集/已验证分开）。

## 交易标准模型

历史交易继续写入 `transfer_history`（V4.3 已存在），本版本新增：

- `transfer_windows`：赛季窗口与扫描状态；
- `global_market_coverage`：窗口/国家/联赛/俱乐部覆盖；
- `transfer_clauses`：结构化条款。

## 严格状态口径

- 只有 `status='completed'` 且非 `synthetic` 的交易进入价格统计；
- `AGREED` ≠ `COMPLETED`；
- 球员俱乐部变化只形成候选，不自动确认交易；
- 未知金额写 NULL，不补 0，不把身价当成交价。

## 去重

- 历史交易：`(fm_save_id, source_record_id)` 唯一；
- 条款：`(fm_save_id, dedupe_key)`，dedupe_key 由来源记录 + 类型 + 金额/比例 + 原始值构成；
- 覆盖：`(fm_save_id, scope_key)`；
- 禁止仅凭球员姓名去重。

## 已知限制

- 无真实历史交易导入文件时，初始化只能返回 `BLOCKED` 或基于存档内已有交易的 `PARTIAL`；
- 不能宣称全球完整采集。
