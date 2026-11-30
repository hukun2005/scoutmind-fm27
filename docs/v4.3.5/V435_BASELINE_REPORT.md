# V4.3.5 Phase 0 — 基准与现状审计报告

版本：**V4.3.5 Real FM27 Validation / Large Save Performance / Windows Release Readiness**
分支：`feature/v4.3.5-real-world-validation`（从本地 `17cf18a` 创建，其文件树与远程 `main` 完全一致）
基准时间：2026-11-30（Asia/Shanghai）
审计方式：真实仓库 / GitHub API / 真实 FM27 进程 / 真实存档扫描产物

> 状态约定：PASS / FAIL / BLOCKED / NOT_RUN / SIMULATED。本报告所有结论均带证据；未执行项不写成通过。

## 1. 仓库与发布状态（PASS）

| 项目 | 实测值 | 证据 |
| --- | --- | --- |
| 远程默认分支 | `main` | `gh api repos/hukun2005/scoutmind-fm27` |
| 远程 main 最新提交 | `d2cc431`（Merge PR #48） | `gh api .../commits/main` |
| main CI | success（run `46423400040`） | Actions runs |
| 本地分支 | `feature/v4.3.5-real-world-validation` | `git branch --show-current` |
| 分支基点 | `17cf18a`，tree `ce69c28d…` | 与远程 main tree 完全相同 |
| 未关闭 PR | 10 个，均为历史分支（#37/#36/#34/#25/#20/#6/#5/#4/#3/#2） | `gh api pulls?state=open` |
| 独立未关闭 Issue | 0（10 个 open 全部是 PR） | `gh api issues?state=open` |
| 工作区 | 干净（仅新增 `artifacts/v435` 扫描输出，未入库） | `git status` |

## 2. 版本与组件

| 组件 | 版本 | 备注 |
| --- | --- | --- |
| Desktop（Electron） | `4.3.4` | `desktop/package.json` |
| Backend API | `0.1.0` | `backend/app/config.py` `Settings.version` |
| LiveReader | `0.1.0` | `status --json` 返回 `readerVersion` |
| Agent | `0.1.0` | 与 LiveReader 同目录发布 |
| FMSuperScout（内置读取内核） | `1.7.4` @ `323da84` | `third_party/FMSuperScout/UPSTREAM.md` |
| 布局 | `FM27_1` | 构建 26620374 命中已验证条目 |

**版本闸门（PASS）**：本机真实进程实测 `Compatible`，命中 `appId=4530370;buildId=26620374;pluginProductVersion=27.1.0+2505117`；退出码 0。`26577676`（FM27_0）仍为 candidate，按设计拒绝读取。

## 3. 真实 FM27 环境现状

| 项目 | 实测 | 状态 |
| --- | --- | --- |
| 游戏进程 | `fm.exe` PID 104676，`D:\steam\steamapps\common\Football Manager 27` | PASS |
| 构建 / 插件 | `26620374` / `27.1.0+2505117` | PASS |
| 进程位数/路径识别 | 已识别安装目录、插件 DLL 路径 | PASS |
| 存档目录 | `Documents\Sports Interactive\Football Manager 27\games`，4 个 `.fm` 文件 | PASS |
| 当前加载存档判定 | `save-identity` → `unresolved`，`AMBIGUOUS_SAVE_FILES` | **BLOCKED（待真实载入后复验）** |
| 实时 probe（本轮） | 仅 10 名去重球员（阈值 20），拒绝扫描 | **BLOCKED（游戏未载入存档）** |

真实存档文件（只读观测）：

| 文件 | 大小 | 说明 |
| --- | --- | --- |
| `hu kun-埃弗顿.fm` | 176,237,086 B | 用户当前目标存档 |
| `last save overwrite backup.fm` | 176,253,693 B | 自动备份，非独立存档 |
| `hu kun-北京国安.fm` | 31,856,760 B | 第二存档 |
| `hu kun-大连英博.fm` | 31,407,695 B | 第三存档 |

> 结论：probe 要求“至少 20 名去重球员”，当前进程只找到 10 名，说明进程处于开始界面/未载入存档，不能据此断言 Reader 失效。需用户真正载入“埃弗顿”存档后复验。

## 4. 已存在的真实扫描产物（可离线核验）

今日已产生两份**真实** Reader 扫描载荷（非合成），保存在后端原始导入目录，作为本轮真实数据基线：

| 来源 | 扫描时间(UTC) | 游戏内日期 | 球员 | 俱乐部 | 转会 | 耗时 | dump 大小 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| `raw/2`（埃弗顿，59,131 人） | 2026-11-30T13:50:02 | 2027-05-01 | 59,131 | 65 | 0 | **34,051 ms** | **113,360,829 B** |
| `raw/3`（北京国安，18,614 人） | 2026-11-30T13:41:11 | 2026-02-03 | 18,614 | 25 | 0 | **5,316 ms** | 31,958,301 B |

两份 dump 的 `game` 段均为 `27.1 / 26620374 / 4530370`，`source=fm27_live_reader`，`reader_version=0.1.0`。

## 5. 真实数据暴露的问题（本轮重点）

1. **俱乐部归属大面积为空（REAL）**：`raw/2` 有 58,929 / 59,131 名球员无俱乐部名称，`raw/3` 为 18,574 / 18,614。上游 dump 的 `players` 不携带俱乐部字段，仅有 65 / 25 个孤立 `clubs` 列表。→ 与历史 `club=null` 现象一致，属上游数据结构限制，不得伪装成已解决。
2. **主执教俱乐部/经理缺失（REAL）**：`scan.user_club_uid=null`；`raw/2` 经理名 `kun hu`（confidence=low），`raw/3` 只有经理 ID。→ 需要 ScoutMind 内手动指定本队；身份只能到 CANDIDATE。
3. **中文姓名：dump 无中文，产品侧官方词典覆盖 38.07%（REAL）**：真实 dump 的 `name` 全为拉丁名（如 `Lucas Alexandre`）。产品通过 `app/localization/player_name_zh.py` 使用 FM27 官方 `lang_db.dat` 词表与渲染缓存解析中文名，实测 22,510/59,131 = 38.07% 可解析（无 AI 翻译），其余回退原名。→ 不得宣称 100% 中文名，也不得自行翻译。
4. **转会/agreed 交易缺失（REAL/BLOCKED）**：两份 dump 的 `coverage.agreed_transfers=false`、`transfers=false`、`transfers` 数组为空。→ Phase 1.4 只能 BLOCKED，不得编造金额或状态。
5. **上游版本自检 `versionOk=false`（REAL）**：上游按更早版本假设解析当前游戏，字段可靠性需复核；ScoutMind 的版本闸门独立验证通过。
6. **存档 `game_version/game_build` 未持久化（疑似 BUG）**：`raw/3` dump 明确含 `27.1 / 26620374`，但 API 的 `saves` 对该存档返回 `game_version=null, game_build=null`。→ Phase 1/2 需定位导入时未回填的问题。
7. **开发库 schema 陈旧（环境问题）**：`backend/data/scoutmind.db` 缺少 `background_tasks` 表，以默认配置启动会 `no such table: background_tasks` 崩溃；打包应用的 `%APPDATA%\ScoutMind FM27\data\scoutmind.db` 为当前 schema（76 表）。→ 影响开发/复现，Phase 5/6 记录并给出处置。
8. **旧应用库出现两个 `is_active=1` 存档**：`%APPDATA%\ScoutMind FM27\data\scoutmind.db` 中 id=1、id=2 同时 active。→ Phase 2 需验证新代码是否已修复“多活跃存档”。

## 6. 测试与构建基线（继承 V4.3.4，本轮 Phase 8 复跑）

| 套件 | V4.3.4 结果 |
| --- | --- |
| ScoutMind.FMReader.Tests | 343 passed / 0 failed |
| ScoutMind.Reader.Tests | 61 passed / 0 failed |
| 后端 pytest | 1025 collected；1021 passed / 4 skipped |
| 前端 build | PASS |
| Playwright | 158 passed |
| Reader 发布 | LiveReader 37,979,796 B；Agent 38,056,034 B |

安装包（V4.3.4）：`release/ScoutMind-FM27-Setup-x64.exe`，173.2 MB，`4.3.4`，**UNSIGNED**，SHA256 `34a4b120f378ef0c20822f5ab5c8f8659053a6f5d0c1d05faf8fd61eb1056e7e`。

## 7. 已知缺口（进入 V4.3.5 时必须保留状态）

| 项目 | 进入 V4.3.5 时状态 |
| --- | --- |
| 真实 FM27 进程识别/版本闸门 | 代码 PASS；本轮实时 probe BLOCKED（未载入存档） |
| 真实球员字段抽样核对 | NOT_RUN（需游戏界面与 Reader 同屏比对） |
| 中文姓名真实性 | 真实数据无中文名 → 规则验证可做，覆盖率 BLOCKED |
| agreed 转会 | 真实数据无记录 → BLOCKED |
| 成长快照 | 需两个真实时间点 → 部分 BLOCKED |
| 真实 A→B→A | 需用户切换存档 → NOT_RUN |
| 18k/74k 真实性能 | 已有真实扫描耗时（5.3s / 34.1s），查询侧待测 |
| 100k 压力 | 需合成数据 → NOT_RUN |
| 干净安装/升级/卸载 | NOT_RUN / BLOCKED |
| 代码签名 | 未签名（无证书） |

## 8. 结论

- 仓库、版本闸门、构建基线可信，V4.3.4 已合并且 CI 绿。
- 真实数据已具备（埃弗顿 59,131 人 / 北京国安 18,614 人），但有明确上游限制：无俱乐部映射、无转会、无中文名、经理身份弱。
- 实时 probe 当前 BLOCKED，需真正载入存档；这将被如实记录，不会包装为 PASS。
