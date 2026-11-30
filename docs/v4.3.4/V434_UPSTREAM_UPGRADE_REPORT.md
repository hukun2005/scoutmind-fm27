# V4.3.4 Phase 2 — 上游 1.7.4 选择性升级报告

## 1. 升级范围

| 项 | 值 |
| --- | --- |
| 上游仓库 | https://github.com/mavarobli/FMSuperScout |
| 原固定版本 | `v1.7.3` / `6cf8f87af24108d17667e415bb43f1c99eb6995e` |
| 新固定版本 | `v1.7.4` / `323da84646db723f0da1cbf115b151cb17bedec2` |
| 上游提交范围 | `v1.7.3..v1.7.4` 共 15 个提交 |
| 纳入提交 | `94fa5ff`（FM 27.1 支持 + dump 替换重试）、`d6c659e`（发布说明中的同一修复）所对应的内核改动 |
| 排除提交 | `stats:` 下载计数、Mac 工作流、Release notes/SHA-256 等非读取内核内容 |

`git diff v1.7.3 v1.7.4 -- core/` 实际只有两个文件：

- `core/Fields.cs`：+16 / −6
- `core/Dumper.cs`：+33 / −3

## 2. `Fields.cs`：VerifiedMinors

改动内容：

- `public int SupportedMinor` → `public int[] VerifiedMinors = { 3 }`
- `SupportedMinor => VerifiedMinors[^1]`（数组升序，末位为最新）
- `SupportedVersion` 仍为 `"{Major}.{Minor}"`
- 新增 `IsVerified(int minor)`
- `FM27`：`VerifiedMinors = new[] { 0, 1 }`
- `FM26` 保持 `{ 3 }`

ScoutMind 侧影响：

- `Fields.FM27` 的字段偏移**没有任何变化**，`LayoutConsistency` 的 27.1 对比仍然全部一致（测试已覆盖）。
- dump `meta.supportedVersion` 由 `27.0` 变为 `27.1`，`meta.versionOk` 在 27.1 上由 `false` 变为 `true`。这是对事实的修正，不是放宽授权。
- ScoutMind 扫描授权仍由 `VersionGate`（构建号 `26620374` → `FM27_1` → `verified`）与 `CompatibilityRegistry` 决定；`26577676`（27.0）仍是 `candidate`，继续拒绝扫描。

## 3. `Dumper.cs`：版本判定与文件替换重试

### 3.1 版本判定

```csharp
VersionOk = layout != null && F.IsVerified(minor);
```

替换原来的 `minor == F.SupportedMinor`。

### 3.2 ReplaceWithRetry

- 仅捕获 `UnauthorizedAccessException` / `IOException`；
- 最多 12 次，间隔 `min(250ms × 次数, 2000ms)`，总等待约 15 秒；
- 第一次失败写 `Host.Warn`；
- 最终失败抛出 `IOException`，包含目标文件名、目录、原因与处置建议；
- 仍然保持“先写 `.tmp`，`Close()` 后再移动”的原子写入顺序；
- 失败时源 `.tmp` 保留、目标旧文件不被破坏（测试已覆盖）。

ScoutMind 本地适配（已写入 `patches/0001-outdir-override.patch` 与 `UPSTREAM.md`）：

- 保留 `SCOUTMIND_FMREADER_OUTDIR` 覆盖 `OutDir`；
- 将 `ReplaceWithRetry` 参数化为 `internal static void ReplaceWithRetry(string src, string dst, int attempts = 12, int delayCapMs = 2000)`，默认行为与上游一致，仅用于让测试验证失败路径而不必等待约 15 秒。

## 4. 未纳入的上游内容

`app/`、`scanner/Program.cs`、`mac/`、`plugin/`、`installer/`、`stats/`、上游 UI 与本地数据库结构，与任务书第四节一致，继续排除。

## 5. 验证

| 验证项 | 结果 | 证据 |
| --- | --- | --- |
| 第三方文件与上游 1.7.3 基线 | PASS | 5 个文件 SHA-256 完全一致；`Dumper.cs` 仅 OutDir 补丁 |
| 1.7.4 内核升级编译 | PASS | `dotnet build` 0 error（60 个上游既有 nullable 警告，未新增错误） |
| `Fields` 版本声明 | PASS | 新增 6 个用例：`{0,1}` 验证、`SupportedVersion=27.1`、未知 minor/主版本拒绝 |
| 布局偏移一致性 | PASS（回归） | `执行布局：FM27_1 与上游 Fields.FM27 的偏移完全一致` |
| 替换重试成功路径 | PASS | 目标被占用后释放 → 完成替换，`.tmp` 消失 |
| 替换重试失败路径 | PASS | 持续占用 → 抛 `IOException`，旧文件与 `.tmp` 均保留 |
| `ScoutMind.FMReader.Tests` | PASS | 343 passed / 0 failed（升级前 337，新增 6） |
| `ScoutMind.Reader.Tests` | PASS | 57 / 57 |

## 6. 回滚条件与结论

回滚条件（本次均未触发）：

1. `LayoutConsistency.Compare` 出现任何偏移差异；
2. `VersionGate`/`CompatibilityRegistry` 配置校验冲突；
3. 编译错误或既有测试回归。

结论：升级 PASS。仅同步两个内核文件的审查改动，保留本地 `OutDir` 补丁并新增可测试性参数；ScoutMind 的版本闸门、布局验证与扫描授权逻辑未改变。
