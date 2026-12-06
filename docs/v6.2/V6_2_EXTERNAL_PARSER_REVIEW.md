# V6.2 外部公开技术实现调研

任务书 §5 要求评估 fmsave、fm-data、FM26/FM27 存档解析器与公开数据结构研究的实际代码、兼容版本、许可证。

## 1. fmsave 0.17.0（已安装并实测）

| 项目 | 值 |
| --- | --- |
| 版本 | 0.17.0 |
| 许可证 | MIT |
| 支持存档 | Football Manager 26 / 27 |
| Python | ≥ 3.12 |
| 本机实测 build | `27.1.1+2511875`（fmsave 会警告该 build 未完全验证，借用 27.0.0 布局） |
| 读取模式 | 只读 |

公开 Reader 能力（`fmsave.Save` 方法）：

- 球员/职员：`players`、`staff`、`contracts`、`player_season_history`、`player_season_stats`、`player_match_stats`
- 俱乐部/财务：`clubs`、`finances`、`facilities`、`stadiums`、`sponsorships`
- 赛程/赛事：`fixtures`、`league_tables`、`competitions`、`competition_rules`
- 当前转会相关：`transfer_offers`、`loan_offers`、`transfer_windows`
- 其他：`injuries`、`tactics`、`training`、`board_requests` 等

**没有**任何“历史转会事件/历史费用/历史条款”Reader。
`transfer_offers`/`loan_offers` 只覆盖当前报价；`transfer_windows` 只给窗口规则（无赛事关联字段）。

### 结论

- fmsave 可用于读取当前窗口报价与合同，但**不能**提供已结束窗口的完整历史转会。
- 其解析边界之外的结构（`person_record_history_*`、`person_db_changes`、`trade_man`）
  由本项目新增的 `history_sources.py` 做结构级探测；fmsave 未覆盖。

## 2. fm-data / 其他公开解析器

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| fm-data | `NOT_RUN` | 本环境未安装、未运行，不引用未验证结论 |
| 其他 FM26/FM27 解析器 | `NOT_RUN` | 未取得可执行的公开实现证据 |

任务书要求“不得把项目支持球员历史读取等同于支持完整历史转会”。
本次对 fmsave 的核查正是反例：它支持 `player_season_history`，但**不支持**历史转会费。

## 3. 许可证与复用

- fmsave：MIT，允许复用；本项目仅通过公开 API 读取，不复制其内部布局表。
- 未引入任何 GPL/闭源解析器。
- 未使用现实足球数据库或外部网站补齐 FM27 存档事实。
