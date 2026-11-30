# V4.3.2 真实 FM27 环境验证报告（2026-11-30）

本报告只记录本次在真实 FM27 环境上实际执行并观察到的结果。未执行、无法执行或只完成一部分的项目，分别标记 `NOT_RUN`、`BLOCKED`、`PARTIAL`，不把未验证写成通过。

## 1. 环境

| 项目 | 值 |
| --- | --- |
| 游戏 | Football Manager 27，构建 `26620374`，插件 `27.1.0+2505117`，布局 `FM27_1` |
| 存档 | `hu kun-埃弗顿.fm`（用户确认执教埃弗顿），游戏内日期 `2027-01-09` |
| 读取器 | `publish/win-x64/ScoutMind.LiveReader.exe`（重新发布后） |
| 后端 | `backend/.venv` + uvicorn，127.0.0.1:8000 |
| 验证库 | `C:\Users\hukun\Desktop\FM27-v432-verify.db`（由 V4.3.1 真实数据副本升级到 `c0d1e2f3a4b5`） |
| 原库 | `backend/data/scoutmind.db` 未改动，已备份为 `backend/data/scoutmind-before-v432-verify-20261130.db` |
| 前端 | Vite dev server `http://127.0.0.1:5173/` |

## 2. 扫描与导入

- 扫描命令：发布目录下 `ScoutMind.LiveReader.exe scan --output <exports>`。
- 产物：`exports/scan-fmreader-33f0ce76749fae4d.json`（103,070,116 字节）及 `.meta.json`。
- 读取器结果：`status` 兼容、`probe` 通过；扫描得到 **56,962 名球员、36,548 名 staff**，游戏日期 `2027-01-09`。
- 关键告警（上游 dump 原样上报）：
  - `meta.myClub` 为空，需要在 ScoutMind 内手动指定本队；
  - `meta.manager = "kun hu"`，但读取器未把经理身份写进扫描协议；
  - 上游自检 `versionOk=false`（按 27.0.x 假设解析 27.1）；
  - 56,794 名球员没有俱乐部名称；
  - 转会记录 0 条。
- 导入方式：`ScoutMind.Agent.exe sync --file exports/scan-fmreader-33f0ce76749fae4d.json`。Agent 在等待导入完成时以退出码 6 结束并保留待重试队列文件，但后端任务已创建成功。
- 后端导入任务 `#10`：`succeeded`，`player_count=56962`，`transfer_count=0`，耗时约 11 分 51 秒。
- 导入后 `/context/current`：`game_date=2027-01-09`，`context_version` 变化，自动建立 `career_spell_id=1`。

**状态：PASS（扫描/协议转换/导入链路）**；**转会读取：BLOCKED（本次存档 0 条转会记录）**。

## 3. 本队识别与经理身份

- 上游 dump 中每名球员的 `club` 均为 `null`，`meta.myClub=null`；全量文本检索 `Everton` 仅命中球员名，没有俱乐部记录。
- ScoutMind 内 `clubs/search?query=Everton` 与 `query=埃弗顿` 均为 0 条。数据质量显示俱乐部归属覆盖 **231/64,075（0.36%）**。
- 结论：真实埃弗顿无法从当前读取路径获得，**基于真实阵容的本队验证 BLOCKED**。手动指定本队的 API/UI 路径可用，但只能指向扫描里存在的替身俱乐部。
- 经理身份：导入初值为 `UNAVAILABLE`。通过 `POST /squad/career/sync?manager_name=kun hu` 走“用户显式确认”路径只能到 `PENDING_CONFIRMATION`（`verified=false`）。
- 源码核对：`UpstreamDumpMapper.cs` 原先未读取 `meta.manager`，`ScanEnvelope` 也没有经理字段。上游明明提供了 `kun hu`，读取器却丢弃。
- 已修复并真实复测：
  - Reader 信封新增可选 `manager`，`UpstreamDumpMapper` 把 `meta.manager` 原样写入（`source=upstream_meta`、`confidence=low`）；
  - 协议输出 `manager.name/source/confidence`，`ScanPayloadParser` 与 `ScanEnvelopeBuilder` 透传；
  - 后端 `ScanPayload` 接受 `manager`，导入时落成 `PAYLOAD_MANAGER` 低置信度 `SaveEvidence`，仍由身份状态机裁决，不直接赋值；
  - FMSuperScout 适配层同样映射 `meta.manager`。
- 真实复测（导入任务 #12，56,513 名球员，游戏日期 2027-02-14）：证据行 `PAYLOAD_MANAGER(confidence=low)`，`detail.manager_name="kun hu"`；`/context/current` 返回 `name="kun hu"`、`status="known"`、`verified=true`、`identity_state=VERIFIED`。
- 回归：后端相关 62 项用例通过；C# Reader 57 项、FMReader 336 项全部通过。
- 占位 ID 防御：北京国安存档的上游只给 `(260273002)`，Reader 与后端都拒绝把它当经理姓名，身份保持 `UNAVAILABLE`。
- **经理身份：PASS（Reader 自动验证已打通）**。

## 4. 真实数据上的 A→B→A

因埃弗顿不在数据集内，使用扫描里真实存在且有阵容的两支俱乐部做载体：A=`MFC`(id 134)，B=`RFC`(id 135)。

| 步骤 | 任期 | 诊断 | 阵容人数 | context_version（前缀） |
| --- | --- | --- | --- | --- |
| 初始（International FC） | 1 | 2 | 17 | — |
| 切到 A（MFC） | 2 | 3 | 26 | `a57a6bd4…` |
| 切到 B（RFC） | 3 | 4 | 22 | `8c3ca9fe…` |
| 回到 A（MFC） | 4（新建，未复用 2） | 5（新建，未复用 3） | 26 | `683e78dc…` |

- 旧任期关闭：任期 1/2/3 均 `is_current=false`，`end_game_date=2027-01-09`。
- `spell_count=4`，`switch_count=3`；每次切换都生成新的 `career_spell_id` 与新的诊断快照。
- 诊断 5 的 `inputs.career_spell_id=4`、独立 fingerprint，未继承 A1 的基线。
- 切换后经理名按设计被清空（旧俱乐部证据不归因到新俱乐部）。

**状态：PASS（A→B→A 任期隔离/诊断隔离）**；**真实埃弗顿阵容版本：BLOCKED**。

## 5. Agent 任务 stale_context

- 本机 venv 最初缺少 `langgraph==1.2.24` 与 `langgraph-checkpoint-sqlite`，导致所有 Agent 任务以 `AGENT_RUNTIME_ERROR` 失败。按 `backend/requirements.txt` 补装后重启后端。
- 在 A（MFC，任期 8）创建任务 `7cd45ee5-…`，`context_version=49357fc2…`；立即切到 B（RFC，任期 9）。
- 结果：任务 `status=stale_context`，`error_code=AGENT_CONTEXT_STALE`，`step_count=0`，未写报告。

**状态：PASS**。

## 6. 市场知识与数据质量

- `/market/knowledge`：`total_completed=0`、`is_quote=false`、`not_a_quote=true`、`historical_reference=true`、`knowledge_scope=historical`、`sample_sufficient=false`。没有把空样本包装成报价。
- `/data-quality/trust-v2`：CA/PA 覆盖 100%，属性 verified；俱乐部归属 0.36%，统计与转会缺失；`overall_state=stale`（经理身份 CHANGED）。
- 阵容诊断 `unavailable_signals` 明确包含 `injury` 与 `suspension`，伤病/停赛保持 unknown，没有被当作健康。

**状态：PASS（不伪造市场报价与伤病状态）**；**真实转会读取：BLOCKED（上游只扫未执行协议，不导出历史转会；本次 0 deal-records）**。

### 补充：北京国安存档复测（独立 save 3）

- 加载北京国安真实存档后重新扫描：18,614 名球员、7,824 staff、游戏日期 2026-02-03。
- 上游日志仍为 `Transferakkoorden: 0 spelers (van 0 deal-records)`；导入任务 #13 `transfers_created=0`。
- `/transfers/stats?save_id=3`：`availability.transfer_history=false`；`/market/knowledge`：`not_a_quote=true`、`historical_reference=true`。没有把空样本当报价。
- 结论：两个真实存档都没有可读转会记录，**真实转会读取仍为 BLOCKED**；需要上游暴露 deal-records 或换有转会历史的存档再验。
- 存档隔离：北京国安落到独立 save 3（18,614 球员），埃弗顿 save 2 数据未被混入。
- 经理身份：该存档上游只给 `(260273002)`（无姓名）。读取器识别为占位 ID，不写 `manager` 块并给出警告；后端二次防御，不落证据；`/context/current` 保持 `UNAVAILABLE`，没有伪造成 `VERIFIED`。

### 转会读取的根因（用户确认埃弗顿存档有转会记录）

- 用户确认埃弗顿存档内有转会记录；重新扫描（59,130 名球员、游戏日期 2027-05-01）上游仍报 `Transferakkoorden: 0 spelers (van 0 deal-records)`，报文 `transfers=0`。
- 源码定位：
  - `third_party/FMSuperScout/src/Dumper.cs` 的 `ScanAgreedTransfers` 只扫描“已达成但尚未执行”的转会协议，并按记录形状识别 deal 表，不导出已完成的历史转会；
  - `UpstreamDumpMapper.cs` 固定输出 `transfers=[]`，`coverage.transfers=false`、`coverage.agreed_transfers=false`；
  - 因此 ScoutMind 协议层从未收到真实历史转会。
- 结论：真实转会读取 **BLOCKED 属于数据源缺口**（上游只可能提供未来协议，且本次 0 条），不是市场知识模块误判；`/market/knowledge` 的 `not_a_quote=true` 是正确行为。

## 7. 中文姓名

- 数据库中 115,389 名球员，114,562 条有名字，**含中日韩汉字的姓名 0 条**。
- 扫描报文中的国籍、位置是中文（如“巴西”“中后卫”），球员姓名是拉丁字母（如 `Edin Višća`）。
- 用户在游戏界面确认：球员姓名**显示为简体中文**，说明游戏本身有中文姓名，但当前读取路径没有取到。
- 全量 dump 中只有 227 个不同的中日韩字符串，全部是国籍；`曼城`、`皇家马德里`、`埃弗顿`、`梅西`、`武磊` 等姓名/队名均为 0 命中。
- 检查 `data/game_simulation/languages.fmf`（209 MB，zstd 压缩的翻译目录）：解压约 776 MB 后，唯一一次“梅西”出现在解说语“过人如梅西”，不是姓名映射；其余中文串是界面术语。
- 结论：当前读取路径没有中文姓名来源。要满足“游戏内简体中文姓名”，需要新增本地化姓名数据源，或在 27.1 内存布局中读取显示名字段；这属于新功能/格式逆向，不是本次验证能直接修复的缺陷。

**状态：BLOCKED（游戏有中文姓名，读取器/协议只提供拉丁姓名）**。

## 8. 三档分辨率 UI 走查

- 使用 Playwright（headless Chromium）在 1920×1080、1600×900、1366×768 下访问 `/`、`/squad`、`/players`，共 9 张截图。
- 结果：9 个页面均无横向溢出、无控制台错误。
- 截图目录：`C:\Users\hukun\Documents\Trae-CN\temp_20261128_01\screens\`（`report.json` 含每页文本与错误统计）。
- 发现并修复真实缺陷：后端 `GET /saves/2/user-club` 已返回 `MFC`，但阵容页“当前本队”仍显示“尚未指定”，且页面加载期间**没有任何 `/user-club` 请求**。原因是 `SquadView.vue` 的 `watch(session.activeSaveId)` 只重新加载 `load()`，没有重新加载 `loadUserClub()`。已在分支 `fix/v432-squad-user-club-refresh` 修复为存档确定后同时重载本队；验证结果：首次进入 `/squad` 即发出 `/user-club` 请求（200），页面显示“当前本队 MFC · 你手动指定”，`npm run build` 通过。
- **状态：PASS（三档截图无溢出/无控制台错误；本队显示缺陷已修复并回归通过）**。

## 9. 结论汇总

| 验证项 | 状态 | 说明 |
| --- | --- | --- |
| 真实扫描/协议/导入 | PASS | 56,962 球员，日期 2027-01-09；修复后复测 56,513 球员，日期 2027-02-14 |
| 本队识别（真实埃弗顿） | BLOCKED | 上游 `club=null`，Everton 不在数据集中 |
| 经理身份（Reader 自动） | PASS | `meta.manager` 已透传，真实复测 `VERIFIED` |
| 经理身份（手动确认） | PASS | 手动路径仍保留，`PENDING_CONFIRMATION` 语义不变 |
| A→B→A 任期/诊断隔离 | PASS | 4 任期、3 次切换、诊断不继承 |
| Agent stale_context | PASS | 切队后任务置 `stale_context` |
| 真实转会读取 | BLOCKED | 用户确认存档有转会，上游仍 0 deal-records；只扫未执行协议，不导出历史 |
| 伤病/停赛 | PASS（unknown） | 诊断明确标记不可用 |
| 市场知识不作为报价 | PASS | `not_a_quote=true` |
| 中文球员姓名 | BLOCKED | 游戏显示中文，读取器只提供拉丁姓名；无本地化姓名数据源 |
| 三档分辨率 UI | PASS | 无溢出/无报错；本队显示缺陷已修复并回归 |
| PostgreSQL 16 迁移 | PASS（CI） | 本机未重复执行 |

## 10. 待决事项

1. 已修复：`SquadView.vue` 本队信息首次加载不刷新（分支 `fix/v432-squad-user-club-refresh`，待合并）。
2. 已修复：Reader/协议透传 `meta.manager`，真实复测经理身份达到 `VERIFIED`（同分支，待合并）。
3. 俱乐部归属依赖上游 FMSuperScout 对 27.1 的内存布局支持；在 `versionOk=false` 期间只能维持 BLOCKED，不应在前端伪装成已有阵容数据。
4. 中文球员姓名需要新的本地化姓名数据源（或 27.1 显示名字段读取）；`languages.fmf` 是界面/解说翻译，不包含球员姓名映射。
