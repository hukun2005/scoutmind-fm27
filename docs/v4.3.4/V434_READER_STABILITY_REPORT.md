# V4.3.4 Phase 6 — Reader 稳定性与性能审计报告

## 1. 结论总览

| 能力 | 状态 | 证据 |
| --- | --- | --- |
| 同一进程并发扫描互斥 | PASS | `FMSuperScoutMemoryEngine._scanGate` + `EngineResourceTests` |
| 超时与取消 | PASS | `_scanTimeout` 透传、取消立即失败、超时无数据 |
| 临时目录清理 | PASS | 失败/超时后 `test-tmp` 下无残留目录 |
| 文件原子写入 | PASS | `ScanWriter.WriteAsync` 先写 `.tmp`、flush、再替换 |
| 文件占用有限重试 | PASS | 新增 `ScanWriter.ReplaceWithRetry`（6 次、间隔 ≤250ms）+ 上游 Dumper 重试 |
| 失败不破坏上一份有效文件 | PASS | 新增测试：替换失败旧文件内容不变、`.tmp` 保留 |
| 半成品不进入导入 | PASS | 扫描失败不返回 payload；信封/边车带 SHA-256 与大小 |
| Reader 只读 | PASS | `WinMemorySource` 仅调用 `ReadProcessMemory`，无写入/注入 |
| 存档切换安全 | PASS | `SnapshotSafetyGateTests`、`SaveSwitchDetectorTests`、`LiveReaderSaveSwitchSafetyTests` |
| 连续扫描一致性 | PASS | 同一存档连续 10 次扫描报文完全一致 |
| 诊断与日志 | PASS | `Host.Info/Warn`、边车 `scan-*.meta.json`、warnings/diagnostics |
| 大存档性能（18k/60k/74k） | NOT_RUN | 无真实存档与 FM 进程 |
| 真实 FM27 端到端 | NOT_RUN | 见 Phase 7/8 报告 |

## 2. 并发与生命周期

`ScoutMind.FMReader/Engine/FMSuperScoutMemoryEngine.cs`：

- `_scanGate = new SemaphoreSlim(1, 1)`（第 185 行），扫描入口 `WaitAsync(0)` 非阻塞获取（第 521 行）；已有扫描时立即返回失败原因“已有扫描正在进行，拒绝并发扫描”，不会启动第二个 dump 任务或抢同一工作目录；
- 扫描结束在 `finally` 中 `Release()`（第 536–538 行），异常/取消都不会遗留全局锁；
- `scanTimeout` 优先取构造参数，否则读配置（第 219 行），并原样传给 `_dumpProvider.ReadAsync`（第 599 行）。

测试证据（`EngineResourceTests.cs`）：

- 超时参数真正传给读取器；
- 读取超时返回失败、无 payload；
- 并发扫描被拒绝且不抢 dump 目录，首个扫描仍能正常完成；
- 失败后临时工作目录被删除。

`StabilityTests.cs` 另覆盖：读取进程退出时返回失败而不是空数据；扫描前已取消立即失败；同一存档连续 10 次扫描报文完全一致；无合同球员不中断扫描。

## 3. 文件安全

### 3.1 Reader 输出层（本次增强）

`ScoutMind.Reader/ScanWriter.cs`：

- `WriteAsync` 先序列化信封、计算 SHA-256，再用 `WriteAtomicAsync` 写 `.tmp`（`FileShare.None`、`flushToDisk: true`），最后替换目标；
- 本次新增 `ReplaceWithRetry(source, target, attempts=6, delayCapMs=250)`：只捕获 `IOException`/`UnauthorizedAccessException`，间隔 `min(50ms×次数, 250ms)`，上限约 0.75s；最终失败抛 `IOException`，信息包含目标路径并说明“临时文件已保留，旧文件未被破坏”；
- 替换失败不会删除旧文件，也不会用半成品覆盖。

新增测试（`ScoutMind.Reader.Tests/ScanWriterTests.cs`，4 项全部通过）：

1. 写入信封与边车，`.tmp` 不残留；
2. 同一 `scan_id` 重写会替换内容且保持有效 JSON；
3. 目标被占用时有限重试后抛 `IOException`，旧文件内容不变，`.tmp` 保留；
4. 写入阶段失败（`.tmp` 路径被占用）时上一份有效文件保持原样。

### 3.2 上游 dump 层

`third_party/FMSuperScout/src/Dumper.cs` 在 Phase 2 已升级为 1.7.4 的 `ReplaceWithRetry`（12 次、间隔 ≤2s、原子替换），并保留 ScoutMind 的输出目录补丁与可测试参数化。相关测试见 `UpstreamUpgradeTests.cs`。

### 3.3 半成品不导入

- 扫描失败时 `ScanResult.PayloadJson` 为空，Reader 不会写出信封；
- 信封与边车记录 `EnvelopeSha256`、`EnvelopeSize`，后端导入前仍做 schema 校验；
- 后端导入以 `scan_id` 幂等，半写入文件不会产生完成标记。

## 4. 只读保证

`Engine/WinMemorySource.cs` 注释与实现均为只读：所有读取经 `ReadProcessMemory`，不写游戏内存、不注入、不修改存档。代码库中不存在 `WriteProcessMemory` 调用；Reader 只通过外部扫描器 dump 获取数据，ScoutMind 不向 FM 进程写入。

## 5. 存档切换与数据隔离

- `Discovery/SnapshotSafetyGate.cs`：不完整/不安全快照不得提交；
- `Discovery/SaveSwitchDetector.cs`：存档身份变化检测；
- 对应测试 `SnapshotSafetyGateTests`、`SaveSwitchDetectorTests`、`LiveReaderSaveSwitchSafetyTests` 全部通过；
- 后端侧存档隔离见 Phase 3 报告（A/B 隔离、跨存档快照拒绝）。

## 6. 日志与诊断

- 上游 `Host.Info/Warn` 输出扫描规模、Deal Table 计数、重试与失败原因；
- Reader 每次扫描写 `scan-{id}.json` 与 `scan-{id}.meta.json`（退出码、耗时、stdout/stderr 路径、哈希、warnings、diagnostics）；
- 诊断信息留在 Reader/技术报告层，不进入普通用户页面。

## 7. 性能（NOT_RUN）

本阶段**没有真实存档**，未执行 18k / 60k / 74k 球员的性能测量，不提供任何模拟性能数字。

已具备的工程措施（仅说明实现，不作为性能结论）：

- 上游 Deal Table/内存扫描分块读取，块间保留一条记录重叠；
- 每 worker 独立缓冲区（`BufPool`），避免大扫描频繁分配；
- 后端成长榜单 SQL 预筛选、分页物化与按存档缓存（Phase 3）；
- 后端列表优先使用 `latest_snapshot_id`，不聚合全部历史。

后续测量步骤：

1. 准备真实 18k/60k/74k 存档，记录每次扫描耗时、dump 大小、峰值内存、CPU；
2. 记录后端导入耗时、数据库写入耗时、球员列表首屏耗时；
3. 连续扫描 3 次取中位数，并记录失败/重试次数；
4. 结果写入 `V434_TEST_REPORT.md`，在此之前保持 NOT_RUN。
