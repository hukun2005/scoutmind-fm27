# V4.2.3 FM27 真实数据验收记录

> 执行时间：2026-11-29 11:0x（本机真实 FM27 正在运行）
> 工具：`release-assets/live-reader/ScoutMind.LiveReader.exe`（由本仓库源码 publish，v4.2.2 代码）
> 原则：只读读取游戏内存；导入写入一次性临时库，未触碰用户数据库。

## 1. 环境

| 项目 | 值 |
|---|---|
| FM27 进程 | `fm.exe`，PID 125068 |
| 游戏构建号 | `26620374` |
| Reader 布局 | `FM27_1` |
| Reader 版本 | `0.1.0` |
| 兼容性判定 | **Verified / Compatible**（`live_reader status`） |
| 系统时间 | 2026-11-29 |

## 2. 连接与存档身份

```
ScoutMind.LiveReader.exe status  --json
  → ok: true, compatible: true, state: verified

ScoutMind.LiveReader.exe world-date --json
  → date: 2028-03-05, confidence: heuristic, candidates: 1
  → local_season_year: 2028

ScoutMind.LiveReader.exe save-identity --json
  → state: unresolved
  → issues: ["AMBIGUOUS_SAVE_FILES"]（检测到 2 个存档文件，无法唯一确定当前存档）
```

**结论：** 连接、进程识别、游戏日期读取均成功；但**当前存档身份无法自动唯一确定**。
这是真实环境暴露的问题，需要用户选择当前存档（高级诊断）或关闭其他存档后重试。

## 3. 真实扫描

```
ScoutMind.LiveReader.exe scan --output %TEMP%\fm27scan --timeout 720 --json
```

| 指标 | 值 |
|---|---|
| 结果 | **成功**（exit 0） |
| 耗时 | 10.7s |
| 扫描候选人 | 7,870,000（7.87M） |
| 球员 | **46,293** |
| 职员 | 42,026 |
| 无法读取比例 | 4.1% |
| 内存压力（扫描期） | 95% |
| 输出 | `%TEMP%\fm27scan\scan-fmreader-1edf7f9060856846.json`（80 MB） |
| `scan.gameDate` | **2028-03-04**（由球队赛程交叉推导，0 个冲突票） |
| `scan.players` | 46,308 |
| 转会记录 | 0 |
| 用户俱乐部 UID | null |

### 与旧数据的对照（关键发现）

| 数据来源 | 游戏日期 |
|---|---|
| 存档 2 的历史 148,070 条快照 | 2026-07-14（全部相同） |
| 本次真实扫描（2026-11-29） | **2028-03-04** |
| `world-date` 启发式 | 2028-03-05（与赛程推导差 1 天） |

说明：旧快照全部是 2026-07-14 的同一游戏日；本次读取到的真实游戏日期已推进到 2028-03。
两者不矛盾（用户推进了游戏），但证实 **`world-date` 启发式与赛程推导存在 1 天差异**，
真实验收时应以 `scan.gameDate`（赛程交叉校验）为准。

## 4. 导入闭环（一次性临时库，非用户数据）

```
临时库：%TEMP%\sm-v423\acceptance.db
alembic upgrade head → 新建存档 → ScanImporter.import_payload()
```

| 项目 | 结果 |
|---|---|
| 迁移 | PASS（空库 → head） |
| 导入启动 | PASS |
| 导入写入量 | 约 117 MB（球员/快照/属性派生表） |
| 导入完成 | **未在 20 分钟内完成 → `PARTIAL`** |

**发现（重要）：** 真实 46,308 人扫描的导入非常慢。数据库按球员逐条提交（每次 fsync），
20 分钟后仍在写入。按当前实现，一次完整真实导入预计需要 25–35 分钟。

这不是功能错误，但明显影响首次使用体验，已记录为后续优化项（建议改为分批事务提交，
例如每 500 人一次 commit + 失败重试），本轮未擅自改动导入事务语义。

## 5. 转会数据

本次真实扫描 `transfers = 0`：该存档当前没有可读取的转会记录。

| 类别 | 状态 |
|---|---|
| 已完成买入 / 卖出 | `NOT_RUN`（无数据） |
| 租借 / 自由转会 / 附加条款 | `NOT_RUN` |
| 未完成交易不计入已完成 | 由既有测试覆盖（后端分类测试通过） |
| 金额缺失不默认 0 | 由既有测试覆盖（NULL 保持） |

## 6. A/B/A 存档切换

真实环境当前只操作一个存档（且存档身份为 `AMBIGUOUS_SAVE_FILES`），无法进行真实 A/B 切换。
逻辑隔离由后端测试覆盖并通过（`test_v422_game_clock`：A/B/A 日期隔离）。

状态：`BLOCKED_PENDING_REAL_FM27`。

## 7. 验收结论

| 验收项 | 状态 |
|---|---|
| 真实 FM27 连接 | **PASS** |
| Reader 扫描 | **PASS**（46,293 人 / 10.7s） |
| 游戏日期识别 | **PASS**（2028-03-04，赛程交叉校验） |
| 当前存档身份唯一确定 | **FAIL**（`AMBIGUOUS_SAVE_FILES`，需用户选择/清理存档） |
| 扫描人数与导入人数可解释 | PARTIAL（扫描 46,308；导入未在时限内完成） |
| 重复导入不重复产生数据 | PASS（既有幂等测试） |
| 自动修复不破坏原始记录 | PASS（既有审计测试） |
| 页面读取最新数据 | NOT_RUN（导入未完成） |
| 切换存档数据不混合 | BLOCKED_PENDING_REAL_FM27 |
| 真实转会统计 | NOT_RUN（扫描结果 0 条） |

## 8. 需要用户确认 / 后续动作

1. 打开 ScoutMind「游戏数据 → 高级诊断」，在多个存档文件中**指定当前存档**，使存档身份可唯一确定。
2. 首次真实全量导入约需 25–35 分钟，请勿中途关闭；后续版本会优化为分批提交。
3. 若要进行真实 A/B/A 验证，请准备两个不同存档并在应用内切换。
