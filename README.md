# ScoutMind

FM27 智能球探、球员成长与转会决策平台。Windows 桌面端 + 本地后端，数据全部留在本机。

ScoutMind 读取 Football Manager 27 的可验证数据（游戏运行时快照或存档解析），建立跨时间的球员与交易数据库，
再用确定性统计和可解释的角色评分回答「这个球员值多少」「年轻球员该不该卖」「哪些俱乐部低买高卖」这类问题。
LLM 只负责理解问题与组织解释，所有数字来自数据库和算法。

> **V4.4.6-02（2026-12-01）：CI 根因修复与自动合并基础设施。**
> Vite `server.warmup` 消除 E2E 冷启动竞态，新增 Playwright readiness 检查；新增
> `scripts/ci/triage.py`（10 态 CI 分层 + 9 类根因分类）与 PR 验收模板。PR #51 全绿后
> Squash 合并为 `a6e8480`。仓库已启用 Auto Merge 与 `main-protection` Ruleset
> （必需检查 `Quality Gate (required)`、要求分支与 main 同步、禁止强推/删除），
> 配置可复现于 `scripts/ci/ruleset-main.json`。
>
> **V4.4.6（2026-12-01）：核心完整性、预算纠偏与自动交付防故障。**
> 覆盖统计拆成 `DISCOVERED / CAPTURED / VERIFIED / FAILED / UNSUPPORTED / REVIEW_REQUIRED`，
> CSV 导入不再提升自动采集覆盖率；扫描状态引入 8 态状态机，存在交易不再等于 `COMPLETED`；
> 窗口按国家/联赛参考策略推导并区分历史/开放/未来；工资预算与转会预算独立判断（8 种状态）；
> 报价结构比例改为历史样本驱动，样本不足标注 `DEFAULT_TEMPLATE / LOW_CONFIDENCE`；
> 新增无人值守采集调度中心（默认关闭）与 CI `Quality Gate (required)`（支持 `merge_group`）。
> Deal Table / 存档解析 / OCR 仍为 **BLOCKED**，真实 FM27 验收为 **NOT_RUN**。
> 详见 [docs/v4.4.6/V446_CORE_INTEGRITY.md](docs/v4.4.6/V446_CORE_INTEGRITY.md)。
>
> **V4.4.0–V4.4.4（2026-12-01）：全球转会市场学习、条款学习与有限预算引援。**
> 新增转会窗口、全球覆盖、结构化条款、俱乐部买卖租画像、预算四桶模型、预算感知推荐、
> 多结构交易方案与决策反馈；9 个 AI 工具接入现有 Planner。
> 全球历史转自动来源仍为 **BLOCKED**（Deal Table `LAYOUT_UNSUPPORTED`），CSV/JSON 导入为唯一真实可用来源；
> 未导入真实数据时不会宣称全球采集完成。报告见
> [V4.4.0 验收](docs/testing/V4.4.0_FINAL_ACCEPTANCE.md)。
>
> **V4.3.7（2026-12-01）：游戏日期可信度分级与业务隔离。**
> `GameClock` 新增 `VERIFIED_GAME_DATE / OCR_VERIFIED_GAME_DATE / SAVE_VERIFIED_GAME_DATE /
> SYSTEM_FALLBACK / UNKNOWN` 与 `is_verified / evidence / failure_reason`；日期来源贯通到数据库。
> 游戏日期不可信时，合同分桶、合同风险、引援评分、转会雷达等时间相关分析明确暂停，
> 不再用电脑日期静默推算。世界时钟内存字段、Deal Table 与历史转会自动来源仍为 `BLOCKED`。
> 报告见 [docs/testing/V4.3.7_FINAL_ACCEPTANCE.md](docs/testing/V4.3.7_FINAL_ACCEPTANCE.md)。
>
> **V4.3.5（2026-11-30）：真实 FM27 环境验证、大存档性能与 Windows 发布就绪。**
> 真实埃弗顿（59,131 人）与北京国安（18,614 人）存档验证：官方中文名覆盖 38.07%，无 AI 翻译；
> 实时复验（2027-08-21）57,096 人扫描 20.07 s，PA 稳定（6/56,658）。
> 真实 Deal Table 为 BLOCKED（上游 0 deal-records）。
> 导入优化：属性值批量写入 + 姓名/生日内存索引，真实 59k 导入 635 s → 140 s（约 4.5×）。
> 修复真实存档 `game_version/game_build` 未落库。
> 报告见 [docs/v4.3.5/](docs/v4.3.5/V435_FINAL_REPORT.md)。
>
> **V4.3.4（2026-11-30）：FMSuperScout 核心专项研究与选择性升级。**
> 上游 Reader 升级到 v1.7.4（验证 minor 0/1、dump 替换重试 12 次/≤2s），保留输出目录补丁；
> 版本闸门仅对 FM27.1 构建 26620374 放行（26577676 为 candidate，拒绝扫描）。
> Deal Table“已达成未执行”交易在同一球员出现第二个目标时全部保留并标记冲突；
> Reader 输出文件改为有限重试的原子替换，失败不破坏上一份有效文件。
> 新增快照/成长、Deal Table 与文件安全专项测试；角色评分与身价模型完成对比研究，未改动现有权重。
> 真实 FM27 存档验证与性能实测仍为 `NOT_RUN`，历史转会为 `BLOCKED`。
> 报告见 [docs/v4.3.4/](docs/v4.3.4/V434_FINAL_REPORT.md)。
>
> **V4.3.3（2026-11-30）：真实数据源、CI 回归与中文优先收口。**
> 修复 CA 筛选在翻页/排序后丢失（数字筛选改为 `input` 即时生效 + Vite 依赖预打包 + Playwright 串行），
> 修复 Agent 任务“已完成但报告为空”的竞态（终止状态与 `final_result_json` 同事务落库）；
> 上游 `transferTo/transferDate` 不再丢弃，而是作为 **已达成未执行** 交易导入（pending，不计入历史支出）；
> 中文姓名构建工具改为可跨机器运行（自动检测安装/用户目录、参数化、备份、原子写入、审计输出），
> 并在真实 FM27 环境重建词典：save 2 覆盖率 **39.36%**、save 3 **38.54%**，缺失回退英文、无 AI 翻译；
> `PlayerName` 默认只显示中文，英文原名仅在详情核对区显示。
> **历史已完成转会仍为 BLOCKED**（上游只扫 AGREED，存档/运行时无可验证布局）；PostgreSQL 本地迁移、
> 干净 Windows 安装验证为 `NOT_RUN`。LLM 已用智谱 GLM `glm-4-flash` 完成真实联调（`mode=llm-planned`）。
> 报告见 [docs/v4.3.3/](docs/v4.3.3/V433_FINAL_RELEASE_REPORT.md)。
>
> **V4.3.2（2026-11-30）：统一当前俱乐部上下文、Agent 任务隔离与九段式 AI 总监。**
> 新增 `GET /context/current` 统一上下文；`agent_tasks` 绑定 `club_id/career_spell_id/context_version/data_version`，
> 俱乐部切换后旧任务标记 `stale_context`，不写入当前 `AiReport`；新增 `GET /director/brief` 九段式结论；
> 引援需求（`/recruitment/needs`）、七维适配评分（`/transfer/fit/{id}`）、续约方案（`/transfer/renewal/{id}`）、
> 阵容角色与风险中心（`/squad/roles`、`/squad/risk-center`、`/development/plan`）；
> 数据可信度升级为 8 状态并提供可回滚修复审计（`data_repair_records`）。
> 新增迁移 `a8b9c0d1e2f3` / `b9c0d1e2f3a4` / `c0d1e2f3a4b5`；SQLite 升降级往返通过。
> 真实 FM27 A→B→A、真实转会写入仍为 `BLOCKED`；PostgreSQL 16 迁移与高分屏人工视觉走查为 `NOT_RUN`。
> 报告见 [docs/v4.3.2/V432_FINAL_RELEASE_READINESS_REPORT.md](docs/v4.3.2/V432_FINAL_RELEASE_READINESS_REPORT.md)。
>
> **V4.3.1（2026-11-29）：真实数据姓名、经理身份、俱乐部切换与持续诊断收口。**
> 官方中文名来自 FM27 游戏数据（`lang_db.dat` + 比赛录制 + 存档渲染缓存），真实样本覆盖率
> **41.02%（21,475 / 52,348）**，缺失回退英文、不使用 AI 翻译；经理身份五状态机、A/B/A 任期隔离、
> 切换后自动重建诊断与内容指纹增量诊断已通过自动化测试。真实 FM27 经理读取与真实 A/B/A 操作为
> `BLOCKED`，浏览器与真实界面验收为 `NOT_RUN`。报告见
> [docs/v4.3.1/](docs/v4.3.1/V431_BASELINE_AND_INTEGRATION_AUDIT.md)、
> [docs/v4.3.1/V431_FINAL_ACCEPTANCE_REPORT.md](docs/v4.3.1/V431_FINAL_ACCEPTANCE_REPORT.md)。
>
> **历史状态：V3.2.9.2 首版公开发布前稳定性收口（First Public Preview）；真实 FM27 A/B/A 存档切换验收 PASS（generation 1→2→3，两次 `invalidated=true`）。**
> 自研读取器已在 FM27 27.1（build 26620374 / 插件 27.1.0+2505117）验证为 Verified，可扫描；其他版本仍拒绝。
> 后端（658 个用例，0 失败，含存档切换安全、Verified 生命周期账本、审核乐观锁/幂等、转会接口回归）、
> 前端（类型检查 + 生产构建 + 9 条 Playwright）、C# 读取器与 Desktop Agent（334 + 57 + 38 用例）均已通过本地验证；
> 真实 FM27 扫描 44,144 名球员、导入与重复上传去重通过。
> Windows 一键发布包与安装说明见 [docs/release/v3.2.9.2/](docs/release/v3.2.9.2/README.md)，
> 阶段与验收证据见 [docs/evidence/v3.2.9.2/](docs/evidence/v3.2.9.2/)。
> 仓库自带一份明确标注的合成演示数据（`source=synthetic_fixture`），用于在没有真实扫描结果时验证界面和算法。
>
> 数据接入：除自研 C# 读取器外，已接入 [FMSuperScout](https://github.com/mavarobli/FMSuperScout) 的导出
> （独立适配层 + 字段映射报告 + 幂等导入，见 [docs/FMSUPERSCOUT.md](docs/FMSUPERSCOUT.md)）。
> 已用真实导出（FMSuperScout 1.7.3，48,089 名球员）完成审查与导入验收，记录见
> [docs/acceptance/REAL-RUN-2026-11-18.md](docs/acceptance/REAL-RUN-2026-11-18.md)。
>
> 读取器现在自带原生只读引擎（`live-reader/ScoutMind.FMReader`，内嵌 FMSuperScout 内核，MIT）：
> 不再需要单独安装/启动 FMSuperScout，`ScoutMind.LiveReader.exe scan` 默认走内置引擎。
> 版本闸门按构建号 + 插件版本放行；本机 27.1（build 26620374 / 插件 27.1.0+2505117）已验证为
> `Verified`，可直接扫描，见 [docs/FM27-VERSION-VERIFICATION.md](docs/FM27-VERSION-VERIFICATION.md) 与
> [docs/acceptance/VERIFY-2026-11-20-SM012-READER.md](docs/acceptance/VERIFY-2026-11-20-SM012-READER.md)
> （同一存档连续 10 次真实扫描）。候选构建仍会被拒绝，这是版本闸门的预期行为。
>
> 这份导出没有 `clubs` 数组、没有俱乐部 ID，也没有主执教俱乐部：ScoutMind 用独立的俱乐部解析层
> （稳定 uid + 来源 + 可信度）、手动指定本队与阵容 CSV 导入来解决，见
> [docs/CLUB_RESOLUTION.md](docs/CLUB_RESOLUTION.md)。
>
> V2 已落地的分析能力：阵容智能（六维评分 + 位置深度 + 短板 + 接班）、智能球探引擎（位置模板 + 六维球员评分 +
> 隐藏价值 + 候选名单）、转会情报（成交分位 + 成本模型 + 投资效率 + 交易类型体系 + 复盘）、球员发展（成长速率 +
> 建议 + 潜力区间）、比赛表现分析（分位置产出 + 同位置百分位 + 趋势）与 AI 体育总监（14 个业务工具 + 四类可靠性 + 引用）、身份复核中心、转会模拟器、成长预测与自动引援推荐。
> 每个分数都标注了数据依据与缺失项，口径见 [docs/MODELS.md](docs/MODELS.md)；
> V3 任务状态见 [docs/SCOUTMIND-V3-IMPLEMENTATION-REPORT.md](docs/SCOUTMIND-V3-IMPLEMENTATION-REPORT.md)。
>
> 本机实测：Steam Build `26620374`、`game_plugin.dll` `27.1.0+2505117`（路径 `fm_Data\Plugins\x86_64`），
> 兼容条目为 `Verified`，`probe` 通过、`scan` 可读取真实存档。未验证的构建仍会返回
> `Unknown`/`candidate` 并拒绝扫描；界面上的数字只有在该存档完成真实扫描后才有意义。

## V4.0-02 核心页面 UI/UX 重设计（2026-11-28）

- 统一信息层级：**结论 → 指标 → 风险/机会 → 明细 → 高级分析**；结论层使用 `InsightPanel`，指标使用 `StatStrip`，
  缺失值显式显示 `—`，不按 0 计算。
- 球员探索 / 详情 / 对比：结论与决策摘要优先，详情新增分组锚点；对比新增差异结论与领先标记。
- 引援机会 / 转会情报：优先机会卡（理由/风险/成本/覆盖率）与成交事件前置，完整表格与资金流向保留。
- AI 足球总监 / 球探助手 / 转会总监：任务卡 → 结构化报告（目标/依据/风险与缺口/下一步/来源）；
  转会总监明确「报价由确定性引擎计算，AI 不决定金额」。
- 游戏数据 / 存档管理：同步状态与存档状态结论优先，高级工具与审计默认折叠；切换存档前二次确认，
  有在途导入任务时明确提示风险。
- 未改动后端 API、数据库、存档隔离、自动修复与 Agent 工具；真实 FM27 页面验收为 `NOT_RUN`。
- 详情与截图见 [docs/reports/V4.0-02-UI-UX-REPORT.md](docs/reports/V4.0-02-UI-UX-REPORT.md)、`docs/v4/screenshots/`。

## V3.3.0 一键数据体验（2026-11-26）

- 数据中心对普通用户只保留三块：**游戏连接**、**文件导入**、**数据状态**；技术参数移入「开发者诊断（高级）」。
- 全站改为中文导航（总览 / 球探分析 / 数据管理 / 工具），新增系统设置页；首页与球员中心区分“没有数据”和
  “筛选无结果”，分别给出同步/清除入口。
- 导入只需选择文件：后端自动识别扫描 JSON / NDJSON / FMSuperScout 导出，自动校验、去重与三级修复
  （确定性标准化 → 有依据补全 → 不可安全修复则隔离），导入后验证批次与跨存档归属。
- 修复审计落 `data_repair_audits`（只追加，记录前后值、规则、规则版本与批次），migration `c3f5a1b7d9e2`。
- 新接口与响应见 [docs/API.md](docs/API.md)；引擎设计见
  [docs/architecture/AUTOMATIC_DATA_IMPORT_ENGINE.md](docs/architecture/AUTOMATIC_DATA_IMPORT_ENGINE.md)。
- 验收：新增 34 个 data-hub 用例通过，针对性回归通过，前端类型检查 + 构建通过，Playwright 16/16 通过，
  迁移升级/回滚/安全门禁通过。真实 FM27 一键导入验收为 `NOT_RUN`（验收时游戏未运行，不使用合成数据冒充）。

## 目录结构

```
scoutmind/
├── backend/          FastAPI + SQLAlchemy + Alembic（球员、快照、统计、转会、阵容/球探/发展/表现、AI 工具）
├── frontend/         Vue 3 + TypeScript + Element Plus + ECharts（8 个主分析页 + 3 个辅助页，深色专业风格）
├── live-reader/      C#/.NET 只读读取器 CLI（Steam 检测、版本校验、probe、scan）
├── desktop-agent/    C#/.NET 桌面代理（调度扫描、导出、同步到本地 API）
├── database/         PostgreSQL 初始化说明与迁移入口
├── docs/             产品、架构、协议、FMSuperScout 接入、模型口径、安全文档
├── samples/demo/     合成演示扫描报文（JSON，可直接导入）
├── scripts/          安装、启动、导入、演示数据、Windows 发布脚本
├── tools/            运行期验收（runtime-acceptance：存档隔离 / 取消 / 幂等 / 证据汇总）
├── docker-compose.yml
└── README.md
```

## 快速开始（Windows）

**普通用户：使用发布包**

```powershell
# 解压 ScoutMind-FM27-V3.2.9.2-Windows-x64.zip 后
pwsh -File .\scripts\Check-Environment.ps1   # 环境诊断
pwsh -File .\scripts\Start-ScoutMind.ps1     # 启动（API + 界面，同一端口）
pwsh -File .\scripts\Stop-ScoutMind.ps1      # 停止
```

详见 [docs/release/v3.2.9.2/INSTALLATION.md](docs/release/v3.2.9.2/INSTALLATION.md)。

**开发者：从源码运行**

```powershell
# 1. 后端：创建虚拟环境并安装依赖
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. 初始化数据库（SQLite 默认，零配置）
.\.venv\Scripts\python.exe -m alembic upgrade head

# 3. 生成并导入演示数据（可重复执行，--force 重建）
cd ..
.\backend\.venv\Scripts\python.exe scripts\seed_demo.py --force

# 4. 启动后端（仅 127.0.0.1）
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000

# 5. 前端（另开终端）
cd frontend
npm install
npm run dev        # http://127.0.0.1:5173
```

打开 `http://127.0.0.1:5173` 即可看到概览、阵容智能、智能球探引擎、转会情报、球员发展、表现分析、AI 体育总监与数据中心，
以及球员中心、角色球探、关注名单三个辅助页面。

> 本仓库当前这份拷贝已经装好 `backend/.venv`、`frontend/node_modules` 与演示数据库，可直接运行
> `.\scripts\run-backend.ps1` 与 `.\scripts\run-frontend.ps1`；删掉这些目录后按上面步骤重装即可。

![概览](docs/assets/dashboard.png)

| 阵容智能 | 智能球探引擎 |
| --- | --- |
| ![阵容智能](docs/assets/squad.png) | ![智能球探引擎](docs/assets/recruitment.png) |

| 球员中心 | 转会情报 |
| --- | --- |
| ![球员中心](docs/assets/players.png) | ![转会情报](docs/assets/transfers.png) |

截图来自内置合成演示数据（界面顶部始终显示演示数据横幅），不代表任何真实 FM27 存档。

需要 PostgreSQL 时：`docker compose up -d postgres`，然后设置
`SCOUTMIND_DATABASE_URL=postgresql+psycopg://scoutmind:scoutmind@127.0.0.1:5432/scoutmind` 并执行 `alembic upgrade head`。

## 数据接入：FMSuperScout（推荐先走这条）

[FMSuperScout](https://github.com/mavarobli/FMSuperScout) 是开源的 FM27/FM26 读取器（MIT）。它把整库读成一份 JSON 导出，
ScoutMind 用**独立适配层**读取这份导出：核心业务代码不认识对方格式，转换仍产出标准扫描报文，走同一条幂等导入路径。

```powershell
# 1. 在游戏里按 F9 导出，先跑真实数据审查（P0-1，不写库）
.\scripts\import-fmscout.ps1 -Validate

# 2. 需要字段级细节时再看映射报告（同样不写库）
.\scripts\import-fmscout.ps1 -Preview

# 3. 确认无误后导入（同一份导出重复导入返回 duplicate=true）
.\scripts\import-fmscout.ps1

# 4. 定时同步 / 实时监听（FMSuperScout 每次导出都会写新 dump）
.\scripts\import-fmscout.ps1 -Watch -IntervalSeconds 15
```

也可以在「数据与诊断 → FMSuperScout 接入」里选文件预览/导入，或把 dump 直接拖到「上传扫描数据」（后端自动识别）。

适配报告会列出：映射了哪些字段、导出里根本没有的字段（出场时间、统计、转会、伤病、挂牌状态——相关功能保持
「不可用」）、以及被忽略的隐藏属性和原因。字段映射与安全边界见 [docs/FMSUPERSCOUT.md](docs/FMSUPERSCOUT.md)。

> 真实 FM27 导出尚未在本机核对：适配依据来自上游源码的字段定义。导入前先跑 `-Validate`（P0-1 审查报告），
> 它会给出字段覆盖率、唯一 ID、未知字段、版本兼容与最终结论；`-Validate` / `-Preview` 都不写库。
>
> 验收：`.\scripts\p0-handoff.ps1` 一条命令收齐审查报告、E2E 与读取器记录（输出到 `exports\p0-report-*`），
> 逐步操作见 [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md)。

## 真实数据接入流程（自研读取器）

真实 FM27 数据必须经过「读取器 → 扫描报文 → 导入」三步，任何一步失败都不会写入数据：

```powershell
# 1. 编译并发布 C# 读取器（需要 .NET SDK 10）
.\scripts\publish-windows.ps1

# 2. 检测：未启动游戏时返回 NotFound，不崩溃
.\publish\win-x64\ScoutMind.LiveReader.exe status

# 3. 版本兼容通过后 probe（probe 失败必须停止，不得绕过版本校验）
.\publish\win-x64\ScoutMind.LiveReader.exe probe

# 4. 执行一次只读扫描，输出原始 JSON
.\publish\win-x64\ScoutMind.LiveReader.exe scan --output .\exports

# 5. 导入到本地后端（幂等，使用 scan_id 去重）
.\scripts\import-scan.ps1 -Path .\exports\scan-<id>.json
```

读取器只读取游戏进程内存，绝不写入；版本不匹配时拒绝扫描。兼容清单里的
`Steam App ID 4530370 / Build 26577676 / game_plugin.dll 27.0.1+2503222` 是**候选值**，必须在本机 probe
验证后才允许扫描，详见 `docs/VERSION_COMPATIBILITY.md`。

## 设计原则

- **事实与推断分离**：`source` 字段区分 `fm27_live_reader` / `fm_save_parser` / `manual` / `ocr` / `external` /
  `estimated` / `synthetic_fixture`；界面和 AI 回答都要显示来源。
- **未知值保持 NULL**：CA、PA、隐藏属性、成交费用缺失时写 `NULL`，不用 0 冒充。
- **快照只追加**：`player_snapshots` 以 `(instance, observed_at)` 去重，历史不可被后续导入覆盖。
- **统计优先**：中位数与 25/75 分位优先于平均数；样本不足时拒绝给出精确估值。
- **缺失即标注**：任一评分维度缺少输入时返回 `null` 与缺失原因，并按可用维度重新分配权重，绝不用 0 冒充观测值。
- **事实与推断分开**：AI 回答把数据库事实、模型计算、AI 推断与无法获得的数据分四类呈现，并给出工具级引用。
- **可追溯**：每次统计、估值、评分都带 `algorithm_version`、样本量、字段覆盖率。
- **本地优先**：API 只监听 `127.0.0.1`，可选 `X-ScoutMind-Token` 鉴权，CORS 仅允许本地来源。

## 测试

```powershell
# 后端（413 个用例：导入幂等、快照追加、身份复用、费用口径、统计/相似/估值、权限隔离、候选择确认、
#      阵容六维评分、球员六维评分、隐藏价值规则覆盖、成长速率、表现百分位、交易类型体系、AI 不编造、鉴权）
cd backend
python -m pytest

# 前端类型检查与构建
cd frontend
npm run build

# C# 读取器自检（无外部依赖，离线运行）
dotnet run --project live-reader/tests/ScoutMind.Reader.Tests -c Release
```

## 文档

| 文档 | 内容 |
| --- | --- |
| `docs/PRODUCT_SPEC.md` | 产品定位、模块、场景与验收基线 |
| `docs/ARCHITECTURE.md` | 分层架构、数据流、身份匹配、失败语义 |
| `docs/DATA_PROTOCOL.md` | 扫描报文协议（版本、字段、校验规则） |
| `docs/API.md` | HTTP API 契约（前端与 Agent 的唯一依据） |
| `docs/LIVE_READER.md` | C# 读取器、状态机、CLI、发布 |
| `docs/VERSION_COMPATIBILITY.md` | 版本兼容清单与拒绝策略 |
| `docs/TRANSFER_INTELLIGENCE.md` | 费用口径、统计、相似度、估值 |
| `docs/FMSUPERSCOUT.md` | FMSuperScout 适配层：字段映射、状态/租借扩展、审查报告、三种导入方式、安全与许可证边界 |
| `docs/ACCEPTANCE.md` | P0-5 读取器验收与 P0-6 端到端验收清单，含「需要用户提供什么」 |
| `docs/MODELS.md` | 阵容/球员/发展/表现/成本模型的公式、权重与缺失数据处理 |
| `docs/DATA_MODEL.md` | V2 规格表名与实现表的映射、新增表说明 |
| `docs/SECURITY.md` | 本地鉴权、只读约束、数据与许可证边界 |
| `docs/ROADMAP.md` | 阶段划分、当前完成度、下一步 |
| `docs/SCOUTMIND-V3.2.7.2-IDENTITY-PROTOCOL.md` | 存档身份与会话协议 `save-identity/v1` |
| `docs/SCOUTMIND-V3.2.7.2-IMPLEMENTATION-REPORT.md` | V3.2.7.2 实施与验证结果 |

## V3.2.7.2 存档身份

Agent 自动采集现在会先登记存档身份、开启进程会话并定期心跳；扫描与导入都携带身份/会话上下文。
后端是唯一判定方：仅次证据只能是 `candidate`，`verified` 需要人工确认或第一优先级证据；切换存档会立即使旧会话失效并停止采集。
前端新增 `/save-identity` 诊断页。真实 FM27 游戏内切换与远端 CI 结果仍标记为未完成，详见
`docs/evidence/v3.2.7.2/STATUS.md`。

## 免责声明

ScoutMind 是玩家自用的数据分析工具，与 Sports Interactive / SEGA 无隶属或授权关系，不包含游戏本体、游戏素材或
他人存档。仅使用你自己机器上的存档与运行数据。代码采用 MIT 许可证；游戏数据、商标和素材的权利不随代码许可证
转移，商业化前必须单独审查。
