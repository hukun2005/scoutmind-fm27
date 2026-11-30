# V4.3.4 Phase 7-8 — 测试与真实环境验证报告

## 1. 环境

| 项 | 值 |
| --- | --- |
| 日期 | 2026-11-30 |
| 系统 | Windows（本机） |
| .NET | 10.0.404 |
| Python | 3.13.15 |
| Node | 24.22.1 |
| 分支 | `feature/v4.3.4-fmsuperscout-core-upgrade` |

## 2. 结果总览

| 套件 | 结果 | 命令 |
| --- | --- | --- |
| ScoutMind.FMReader.Tests | **343 passed / 0 failed** | `dotnet run --project tests/ScoutMind.FMReader.Tests` |
| ScoutMind.Reader.Tests | **61 passed / 0 failed**（新增 4） | `dotnet run --project tests/ScoutMind.Reader.Tests` |
| 后端全量 pytest | **1025 collected，exit 0：1021 passed / 4 skipped / 0 failed** | `pytest -q --timeout=180 --timeout-method=thread` |
| 前端类型检查 + 构建 | PASS | `npm run build` |
| Playwright E2E | **158 passed（4.2 min）**，`workers: 1` | `npx playwright test` |
| Reader Windows 发布 | PASS | `pwsh scripts/publish-windows.ps1 -OutputRoot release-assets/live-reader` |
| Windows 安装包 | 见 §5 | `pwsh scripts/build-installer.ps1` |

## 3. 后端全量

`pytest -q --timeout=180 --timeout-method=thread` → **exit 0**：

- 收集 **1025** 项（V4.3.3 为 1014，新增 11 项：快照/成长 4 + Deal Table 7）；
- **1021 passed / 4 skipped / 0 failed**（4 个 skip 为既有环境条件跳过）；
- 首轮新增测试单独运行为 11/11 通过；相关 34 + 70 项回归全部通过。

## 4. Playwright

`npx playwright test`（`workers: 1`）→ **158 passed（4.2 min）**，覆盖球员列表/筛选、中文姓名、货币、转会情报、状态页、AI 总监与稳定性场景。

## 5. Windows 安装包

`pwsh -File scripts/build-installer.ps1 -SkipFrontend` → **PASS（未签名）**：

- PyInstaller 重新打包后端（含本次 importer 改动），退出码 0；
- Reader/Agent 于本次重新发布后打入安装包；
- 产物 `release/ScoutMind-FM27-Setup-x64.exe`，**173.2 MB**（181,585,858 字节）；
- SHA256 `34a4b120f378ef0c20822f5ab5c8f8659053a6f5d0c1d05faf8fd61eb1056e7e`；
- 版本元数据 `4.3.4`；未签名（无证书），Windows SmartScreen 会提示未知发布者；
- 干净 Windows 安装/升级/卸载：**NOT_RUN**（无干净虚拟机）。

## 6. 真实 FM27 验证（Phase 8）

**NOT_RUN**。本次执行环境没有运行中的 Football Manager 27 进程，也没有可用的真实存档与已验证构建：
无法执行真实扫描、真实 Deal Table、真实 A→B→A 存档切换与 18k/60k/74k 性能测量。

因此以下项目保持 NOT_RUN，绝不以模拟数据替代：

- 真实 Reader 识别与版本闸门；
- 真实 Deal Table `0x13` 样本；
- 真实快照跨日期成长；
- 18k/60k/74k 性能；
- 干净 Windows 安装/升级/卸载。

最小验证步骤：

1. 在 FM27 27.1（构建 26620374）中打开存档并有“已同意、下窗生效”的交易；
2. `ScoutMind.LiveReader.exe status` 确认 verified，再执行 `scan`；
3. 用 `ScoutMind.Agent.exe scan --sync` 同步后端，检查球员、成长与 agreed 交易；
4. 切换存档 A→B→A，确认数据隔离；
5. 重复以上扫描，记录耗时、dump 大小、峰值内存，填入性能表。

## 7. 与前一版本对比

| 项 | V4.3.3 | V4.3.4 |
| --- | --- | --- |
| .NET FMReader | 337 | 343（+6 上游升级） |
| .NET Reader | 57 | 61（+4 文件安全） |
| 后端 | 1011 passed / 3 skipped | 1021 passed / 4 skipped（+11 项） |
| Playwright | 158 | 158 |
| 真实环境 | 部分 VERIFIED | NOT_RUN |
