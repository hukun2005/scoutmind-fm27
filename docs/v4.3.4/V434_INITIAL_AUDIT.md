# V4.3.4 Phase 0 — 初始审计与保护

生成时间：2026-11-30
执行分支：`feature/v4.3.4-fmsuperscout-core-upgrade`
执行环境：Windows / .NET 10.0.404 / Python 3.13.15 / Node v24.22.1

## 1. 仓库基准（实时获取，不依赖任务书历史信息）

| 项目 | 实测值 |
| --- | --- |
| ScoutMind 本地分支 | `main` → 已创建 `feature/v4.3.4-fmsuperscout-core-upgrade` |
| ScoutMind HEAD | `cdd7aec4e346f421949aa78d83947eb2645cc8ff`（`docs(v4.3.3): 记录真实 LLM 联调通过（智谱 glm-4-flash）`） |
| `origin/main` | `cdd7aec4e346f421949aa78d83947eb2645cc8ff`（与本地一致） |
| 工作区 | 干净（`git status --porcelain` 无输出） |
| FMSuperScout 上游 `main` | `fee431ee62cd2bfe9a72fde5176e70546b2a1ca1`（2026-11-29） |
| FMSuperScout 最新标签 | `v1.7.4` → `323da84646db723f0da1cbf115b151cb17bedec2`（2026-11-20） |
| ScoutMind 当前固定上游 | `v1.7.3` → `6cf8f87af24108d17667e415bb43f1c99eb6995e`（2026-11-18，见 `third_party/FMSuperScout/UPSTREAM.md`） |
| 上游许可证 | MIT（`third_party/FMSuperScout/LICENSE`，Copyright (c) 2026 mavarobli） |

说明：任务书给出的“当前固定上游提交 `6cf8f87…`”与仓库 `UPSTREAM.md` 一致；上游 `v1.7.4` 标签为轻量标签，指向提交 `323da84`。

## 2. 第三方内核完整性核对

对 `third_party/FMSuperScout/src/` 六个文件与上游 `v1.7.3` 逐文件做 SHA-256 对比：

| 文件 | 与上游 1.7.3 对比 | 结论 |
| --- | --- | --- |
| `Dumper.cs` | 差异仅 `OutDir` 环境变量覆盖（`patches/0001-outdir-override.patch`） | 符合 `UPSTREAM.md` 记录 |
| `Fields.cs` | 完全一致 | 无本地修改 |
| `Host.cs` | 完全一致 | 无本地修改 |
| `Json.cs` | 完全一致 | 无本地修改 |
| `MemScan.cs` | 完全一致 | 无本地修改 |
| `MemScan.Win.cs` | 完全一致 | 无本地修改 |

结论：本地内核没有隐式漂移，后续升级只需处理上游 1.7.4 实际改动的两个文件。

## 3. 上游 1.7.4 变更范围（初步）

`git diff v1.7.3 v1.7.4 -- core/` 只有两个文件：

- `core/Fields.cs`：`SupportedMinor` → `VerifiedMinors[]` + `IsVerified(minor)`；FM27 登记 `{0, 1}`。
- `core/Dumper.cs`：`VersionOk` 改用 `Fields.IsVerified(minor)`；dump 写入改为 `ReplaceWithRetry`（约 15 秒、递增间隔、有限次数，最终抛出可读原因）。

`v1.7.3..v1.7.4` 的 15 个提交中，其余为 `stats:` 下载计数、Mac 工作流与发布说明，不属于读取内核，不纳入。

## 4. ScoutMind 自有架构现状（与本任务相关）

| 能力 | 现有实现 | 位置 |
| --- | --- | --- |
| 版本闸门（构建号主键） | `VersionGate` + `verified-versions.json` | `live-reader/ScoutMind.FMReader/Versioning/` |
| 构建 → 布局解析 | `LayoutResolver`（`26577676`→27.0、`26620374`→27.1） | `live-reader/ScoutMind.FMReader/Layouts/` |
| 布局与上游偏移一致性 | `LayoutConsistency` / `ExecutionConsistencyProbe` | `Engine/`、`Layouts/ExecutionLayout.cs` |
| 兼容性注册表 | `CompatibilityRegistry` + `compatibility-registry.json`（27.1 verified、27.0 candidate） | `Versioning/` |
| 扫描并发控制 | `FMSuperScoutMemoryEngine._scanGate`（`SemaphoreSlim(1,1)`，拒绝并发） | `Engine/FMSuperScoutMemoryEngine.cs` |
| dump 原子写入 | 上游 `.tmp` + `File.Move(overwrite)`；ScoutMind 扫描前清理 stale dump | 上游 `Dumper.WriteJson` + `FMSuperScoutDumpProvider` |
| 协议映射 | `UpstreamDumpMapper`（含 `agreed_transfer`、`coverage.agreed_transfers`） | `Integration/` |
| 快照/成长 | 后端 `player_snapshots` / `latest_snapshot_id` / 发展分析 | `backend/app/` |
| Deal Table | 上游 `Dumper` 读取、`Transfer(status="agreed")`、幂等 `source_record_id` | 上游 + 后端 ingestion |

## 5. 测试与工具链基线

| 项目 | 基线 |
| --- | --- |
| 后端 pytest | V4.3.3 收口时 1011 passed / 3 skipped / 0 failed（本次 Phase 7 重跑） |
| 前端 Playwright | 158 passed（`workers: 1`，V4.3.3 收口基线） |
| C# Reader 测试 | `ScoutMind.FMReader.Tests` 与 `ScoutMind.Reader.Tests` 均为自带控制台运行器（无 xunit 依赖），用例数在 Phase 7 实测记录 |
| .NET | 10.0.404（Reader 目标框架 `net10.0`） |
| Python | 3.13.15 |
| Node | v24.22.1 |

## 6. 保护措施与约束

- 不直接修改 `main`；所有改动在功能分支提交。
- 不删除/覆盖用户数据、存档与数据库；本次不触碰 `backend/.env` 与本地 SQLite 验证库。
- 上游代码只做“选择性升级”：只同步 `Fields.cs` 的 `VerifiedMinors` 与 `Dumper.cs` 的替换重试，保留 `OutDir` 本地补丁。
- ScoutMind 的 `VersionGate` / `CompatibilityRegistry` 仍是扫描授权的唯一依据；上游声明支持某版本不构成放行理由。
- 所有验证结果按 `PASS` / `PARTIAL` / `BLOCKED` / `NOT_RUN` / `SIMULATED` 标注，模拟数据不写成真实游戏验证。

## 7. 阶段映射

| 阶段 | 交付物 |
| --- | --- |
| Phase 1 | `V434_FMSUPERSCOUT_CORE_AUDIT.md` |
| Phase 2 | `V434_UPSTREAM_UPGRADE_REPORT.md` |
| Phase 3 | `V434_PLAYER_SNAPSHOT_REPORT.md` |
| Phase 4 | `V434_DEAL_TABLE_REPORT.md` |
| Phase 5 | `V434_ROLE_MODEL_REPORT.md`、`V434_VALUE_MODEL_REPORT.md` |
| Phase 6 | `V434_READER_STABILITY_REPORT.md` |
| Phase 7-8 | `V434_TEST_REPORT.md` |
| Phase 9 | `V434_FINAL_REPORT.md` + PR |
