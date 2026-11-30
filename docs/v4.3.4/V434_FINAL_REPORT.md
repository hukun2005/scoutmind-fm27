# V4.3.4 最终报告 — FMSuperScout 核心专项研究与选择性升级

版本：**V4.3.4 FMSuperScout Core Upgrade**  
分支：`feature/v4.3.4-fmsuperscout-core-upgrade`（基于 `main` @ `cdd7aec`）  
日期：2026-11-30

## 1. 目标与执行方式

按任务书 Phase 0→9 自动执行，不逐项等待批准；真实数据优先，所有结论标注 PASS / PARTIAL / BLOCKED / NOT_RUN / SIMULATED。本版本不做未经证据支持的重写：

- 不引入第二套 Reader、球员主表、存档识别或经理身份；
- 不猜测内存偏移，不写游戏内存/存档，不把 pending 当 completed，不把市场身价当成交金额；
- 不为过测试修改断言，不跨存档合并同名球员。

## 2. 交付内容

| 阶段 | 交付 | 状态 |
| --- | --- | --- |
| Phase 0 | 仓库/分支/依赖/许可证基线审计 | PASS |
| Phase 1 | 六个上游文件逐文件审计 | PASS |
| Phase 2 | 上游 1.7.4 选择性升级（Fields/Dumper）+ 补丁与文档 | PASS |
| Phase 3 | 快照与成长审计 + 4 项测试 | PASS（真实存档 NOT_RUN） |
| Phase 4 | Deal Table 冲突标记 + 7 项测试 | PASS（自动化）/ NOT_RUN（真实） |
| Phase 5 | 角色评分与身价模型对比研究 | PASS（研究，不改权重） |
| Phase 6 | Reader 稳定性：文件有限重试 + 4 项测试 | PASS |
| Phase 7 | C# / 后端 / 前端 / Playwright 全量回归 | PASS |
| Phase 8 | 真实 FM27 验证 | NOT_RUN（无环境） |
| Phase 9 | 文档、版本元数据、安装包、PR | 见 §6 |

### 2.1 代码改动

| 文件 | 改动 |
| --- | --- |
| `third_party/FMSuperScout/src/Fields.cs` | 升级 1.7.4：`VerifiedMinors {0,1}` + `IsVerified` |
| `third_party/FMSuperScout/src/Dumper.cs` | `VersionOk` 用 `IsVerified`；`ReplaceWithRetry` 12 次/≤2s；保留 `OutDir` 覆盖并参数化 |
| `live-reader/ScoutMind.Reader/ScanWriter.cs` | 新增 `ReplaceWithRetry`（6 次/≤250ms），失败保留 `.tmp` 与旧文件 |
| `backend/app/ingestion/importer.py` | 同一球员第二个 agreed 目标时保留两条并写冲突警告 |
| `desktop/package.json`、`package-lock.json` | 版本对齐 4.3.4 |

### 2.2 测试新增

`UpstreamUpgradeTests` 6 项、`test_v434_player_snapshot.py` 4 项、`test_v434_deal_table.py` 7 项、`ScanWriterTests` 4 项。

## 3. 测试证据

| 套件 | 结果 |
| --- | --- |
| ScoutMind.FMReader.Tests | 343 passed / 0 failed |
| ScoutMind.Reader.Tests | 61 passed / 0 failed |
| 后端 pytest | 1025 collected；1021 passed / 4 skipped / 0 failed（exit 0） |
| 前端 `npm run build` | PASS |
| Playwright | 158 passed（4.2 min） |
| Reader 发布 | PASS（LiveReader 37,979,796 B；Agent 38,056,034 B） |

详见 [V434_TEST_REPORT.md](V434_TEST_REPORT.md)。

## 4. 阶段报告索引

- [V434_INITIAL_AUDIT.md](V434_INITIAL_AUDIT.md)
- [V434_FMSUPERSCOUT_CORE_AUDIT.md](V434_FMSUPERSCOUT_CORE_AUDIT.md)
- [V434_UPSTREAM_UPGRADE_REPORT.md](V434_UPSTREAM_UPGRADE_REPORT.md)
- [V434_PLAYER_SNAPSHOT_REPORT.md](V434_PLAYER_SNAPSHOT_REPORT.md)
- [V434_DEAL_TABLE_REPORT.md](V434_DEAL_TABLE_REPORT.md)
- [V434_ROLE_MODEL_REPORT.md](V434_ROLE_MODEL_REPORT.md)
- [V434_VALUE_MODEL_REPORT.md](V434_VALUE_MODEL_REPORT.md)
- [V434_READER_STABILITY_REPORT.md](V434_READER_STABILITY_REPORT.md)
- [V434_TEST_REPORT.md](V434_TEST_REPORT.md)

## 5. 明确未完成与限制

| 项目 | 状态 | 原因 / 后续 |
| --- | --- | --- |
| 真实 FM27 扫描、真实 Deal Table 0x13、真实成长 | NOT_RUN | 无运行中的 FM27 与真实存档 |
| 18k/60k/74k 性能 | NOT_RUN | 同上；不提供模拟数字 |
| 历史已完成转会 | BLOCKED | 上游无可靠历史实体，继续 CSV/JSON 通道 |
| 青训新星全量覆盖 | PARTIAL | 自动关注只评估 PA 前 200；大存档可能漏人，需直查快照后分批评估 |
| 干净 Windows 安装/升级/卸载 | NOT_RUN | 无干净虚拟机 |
| 代码签名 | 未签名 | 无证书，安装包仅内部测试 |
| PostgreSQL 迁移 | NOT_RUN（本地） | 交由 CI |

## 6. 安装包与 PR

### 安装包

- 命令：`pwsh -File scripts/build-installer.ps1 -SkipFrontend`
- 产物：`release/ScoutMind-FM27-Setup-x64.exe`，**173.2 MB**
- SHA256：`34a4b120f378ef0c20822f5ab5c8f8659053a6f5d0c1d05faf8fd61eb1056e7e`
- 版本：`4.3.4`；**未签名**（无证书）；干净安装/升级/卸载 NOT_RUN

### PR

- 分支：`feature/v4.3.4-fmsuperscout-core-upgrade`
- PR：**#48** — https://github.com/hukun2005/scoutmind-fm27/pull/48
- 未合并 `main`，等待评审。
- 说明：本机到 `github.com` 的 443 直连被重置（代理未运行），分支通过 GitHub API 以相同提交信息与相同文件树重建后推送；已校验远程最终 tree 与本地 `HEAD^{tree}` 完全一致（`a1bc9c4`）。

## 7. 复现命令

```powershell
# C#
dotnet run --project live-reader/tests/ScoutMind.FMReader.Tests/ScoutMind.FMReader.Tests.csproj
dotnet run --project live-reader/tests/ScoutMind.Reader.Tests/ScoutMind.Reader.Tests.csproj

# 后端
cd backend
.\.venv\Scripts\python.exe -m pytest -q --timeout=180 --timeout-method=thread

# 前端
cd frontend
npm run build
npx playwright test

# 安装包
pwsh -File scripts/build-installer.ps1
```
