# V6.3 历史数据抢救

## 结论

逐笔历史成交金额与完整条款在 FM27 存档中**不可抢救**（`BLOCKED_BY_SOURCE`）。
存档不持久化已结束窗口的逐笔费用/条款，任何声称能恢复的做法都会制造假数据。

## 核查过的来源

| 来源 | 能否提供逐笔历史费用 | 状态 |
| --- | --- | --- |
| `transfer_man` | 仅当前/未来窗口 | 滚动，旧窗清空 |
| `trade_man` | 否 | 空占位 |
| `person_record_history_dt` | 否 | 费用字段未校准，禁止当事实 |
| `contract_man` / `news` / `tc_record_man` | 否 | 非交易费用来源 |
| 多份存档差异比对 | 只能恢复身份/俱乐部变化 | 无费用字段 |
| `fmsave finances()` | 俱乐部**月度净额**（聚合） | 可恢复，非逐笔 |
| `fmsave player_season_history()` | 球员赛季所属俱乐部 | 可恢复，无费用 |

## 分级

- `RECOVERED_VERIFIED`：俱乐部月度净转会额、球员赛季所属俱乐部（V6.2）。
- `RECOVERED_PARTIAL`：历史注册变更（无费用，V6.1）。
- `NOT_FOUND`：历史逐笔固定费用/分期/附加/二转/租借费。
- `SOURCE_UNAVAILABLE`：已结束窗口的 `transfer_man` 历史行。
- `CONFLICTING_EVIDENCE`：无（未发现可用于冲突仲裁的第二费用源）。

## 因此采取的策略

不再尝试“抢救”不存在的数据，而是**在数据仍存在时永久捕获**（见 `V6_3_RAW_TRANSFER_LEDGER.md`），
从根本上消除未来再丢失。
