# 球员永久历史快照验收记录（V6.5）

- 验收日期：2026-12-07
- 活动存档：`fm_saves.id=3`，`hu kun-布莱顿`
- 数据库：`%APPDATA%\ScoutMind FM27\data\scoutmind.db`
- 验收方式：真实库只读查询 + 导入/成长自动化测试
- 状态口径：`PASS` / `PARTIAL` / `FAIL` / `NOT_RUN` / `BLOCKED`

> 本记录区分“真实存档验收”和“自动化测试”。没有真实运行证据的项目不写 PASS。

## 1. 快照表结构与规则

| 规则 | 实现 |
| --- | --- |
| 原始快照 append-only | `player_snapshots` 不更新、不删除；重复导入只在完全相同 `observed_at` 时跳过 |
| 同一 game_date 只算一个观测点 | canonical 与成长分析按 `distinct game_date` 折叠；原始行保留 |
| 不同存档隔离 | 所有查询/写入按 `fm_save_id` 过滤 |
| 不使用系统日期 | 快照 `game_date` 来自协议；`game_date_status=verified` 48,350 / 48,350 |
| 不覆盖历史 | 新扫描新增行；`latest_snapshot_id` 只指向最新行 |
| 不模拟键鼠、不改存档 | 导入只读导出/静态存档；运行时内存读取对 build 26797085 关闭 |

## 2. 真实存档验收矩阵

| # | 验收项 | 结果 | 证据 |
| --- | --- | --- | --- |
| 1 | 当前真实存档完整球员读取 | **PASS** | 50,483 个身份实例；48,350 条快照；2,127,400 个属性值 |
| 2 | 俱乐部归属验证 | **PASS（覆盖 89.08%）** | 43,072 条已解析，0 条悬空/跨存档；5,278 条保持 NULL |
| 3 | 不同游戏日期快照保存 | **NOT_RUN（活动存档）** | 活动存档只有 1 个 `game_date`（2026-07-31），不能伪造第二日期 |
| 4 | 同一天重复采集幂等（观测点） | **PASS** | 同日多次扫描只形成 1 个 `game_date` 观测点；`players_with_two_dates=0` |
| 5 | ScoutMind 重启后恢复采集 | **PARTIAL** | 快照已提交，重启后数据仍在；实时采集自动恢复未在真实游戏内验收 |
| 6 | 存档切换隔离 | **PASS** | 存档 `id=1` 与 `id=3` 数据完全分开；自动化测试覆盖同 scan_id 跨存档 |
| 7 | 缺失字段处理 | **PASS** | 身价缺 9,065、合同缺 6,720、俱乐部缺 5,278，全部为 NULL，不填 0 |
| 8 | 异常 CA/PA 检查 | **PASS** | 真实库 0 条越界、0 条 CA>PA；构造异常值测试返回 `INVALID` |
| 9 | 合同到期数据验证 | **PASS（到期日）** | 41,630 条有效；分字段明细 0 条，标记 `NOT_READ` |
| 10 | 比赛统计真实数据验证 | **BLOCKED** | 适配器/读取器不提供统计；`player_statistics=0`，见 MATCH_STATS_SOURCE_AUDIT.md |
| 11 | 转会数据真实记录验证 | **PASS（账本）/ PARTIAL（条款）** | 16,580 条；completed 16,469 / pending 77 / agreed 34；条款仅 144 条已读取/确认 |
| 12 | 数据库迁移与历史兼容 | **PASS** | 迁移 head `g3c4d5e6f7a8`；本次未新增迁移；全量测试运行记录见第 5 节 |

## 3. 历史快照与成长分析

### 3.1 活动存档

| 指标 | 数值 |
| --- | ---: |
| 快照 | 48,350 |
| 不同 `game_date` | 1 |
| 每实例快照数 >1 | 0 |
| 满足 ≥2 个 `game_date` 的球员 | 0 |

结论：成长分析返回“历史观察不足”是**正确行为**。快照覆盖率是 100%，但历史时间点只有 1 个；两者必须分开显示。

### 3.2 旧存档（id=1，非活动）

真实库中存在一个有 4 个游戏日期的存档。修复后 `growth_profile` 对真实球员返回：

```json
{
  "points": 3,
  "dates": ["2026-12-06", "2027-08-21", "2028-05-13"],
  "overall_per_month": -0.5764,
  "recent_per_month": -0.7778,
  "classification": "declining"
}
```

这证明成长引擎在真实多日期数据上可运行；但该存档不是活动存档，不能替代活动存档验收。

### 3.3 本次修复的真实缺陷

修复前，旧存档同一球员返回 7 个点，日期顺序为 `2028-05-13 → 2027-08-21 → 2026-12-06`，产生负区间和 `per_month=null`。

原因：`growth_profile` 直接使用 canonical/legacy 快照列表，未按 `game_date` 去重和排序。

修复：`backend/app/analytics/development.py` 在生成时间线前调用 `_dedupe_by_date()`，同一游戏日只保留最后一次观测，并按 ISO 日期排序。修复后同一球员返回 3 个点、2 个有效成长区间。

回归测试同步更新：`test_v434_player_snapshot.py` 的“同日重扫”现在断言 1 个观测点、无 0 月区间；`test_sm005_transfer_perf.py` 在无并发负载时单独运行通过。

## 4. 同日重复扫描语义

- 原始快照：全部保留（append-only），不删除、不覆盖。
- 观测点：同一 `fm_save_id + player_instance_id + game_date` 只算一个历史观察点。
- 成长分析：按 `distinct game_date` 计算，不以原始行数计算样本量。
- 冲突：同一日期内容不同时，规则引擎标记 `same_day_conflict`，成长分析不自动选边。

新增自动化测试覆盖：

- 同日同内容重复扫描：2 条原始快照，`distinct_game_dates=1`，`players_with_two_dates=0`。
- 同日不同内容：2 条原始快照，仍只有 1 个观测点。
- 不同游戏日期：新增观测点，成长率可计算。

## 5. 测试执行

| 范围 | 结果 |
| --- | --- |
| 新增 `tests/test_v65_data_quality.py` | 8 passed |
| `test_ingestion / test_api / test_p1_security` | pass |
| `test_v421_data_trust / test_v432_data_trust` | pass |
| `test_sm058_longitudinal / test_sm066a_quality_rules` | pass |
| `test_sm061b_canonical_governance / test_sm061e_review / test_p2_data_quality / test_unresolved_canonical_isolation` | pass |
| 前端 `npm run build` | pass |
| 后端全量 `pytest` | **PASS**：exit 0，100%，0 failed；日志 `build-logs/v65_full_pytest.log` |

## 6. 未完成项

| 项目 | 原因 | 状态 |
| --- | --- | --- |
| 活动存档多日期成长 | 活动存档只有 1 个 game_date，需要用户继续游戏并再次扫描 | `NOT_RUN` |
| 游戏重启后实时采集恢复 | 运行时读取器对 build 26797085 返回 Unsupported | `NOT_RUN` |
| 游戏内新交易实时捕获 | 同上，静态导入可用，实时事件未验收 | `NOT_RUN` |
| 比赛统计 | 数据源不提供 | `BLOCKED` |
| 合同明细/旧窗口条款 | 来源未提供或已被游戏清理 | `PARTIAL` |

## 7. 结论

快照保存、存档隔离、缺失值处理、俱乐部归属、同日观测点折叠、成长排序均已通过真实库或自动化测试验证。

活动存档的多日期成长、游戏重启自动恢复、实时交易捕获仍缺少真实运行证据，状态保持 `NOT_RUN`，不得写成 PASS。
