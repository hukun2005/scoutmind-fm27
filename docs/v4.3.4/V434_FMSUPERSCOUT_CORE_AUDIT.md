# V4.3.4 Phase 1 — FMSuperScout 核心代码审计

审计基准：`third_party/FMSuperScout/src/`（对应上游 `v1.7.3`，`6cf8f87`），并与上游 `v1.7.4`（`323da84`）对比。
审计范围：`Dumper.cs`、`Fields.cs`、`Host.cs`、`Json.cs`、`MemScan.cs`、`MemScan.Win.cs`。

## 1. 总览

| 文件 | 行数级别 | 职责 | ScoutMind 侧调用方 |
| --- | --- | --- | --- |
| `Dumper.cs` | ~1500 行 | 扫描编排、对象识别、球员/职员/俱乐部解析、Deal Table、dump 输出 | `Engine/FMSuperScoutMemoryEngine.cs` → `FMSuperScoutDumpProvider.ReadAsync` 调 `Dumper.TryDump` |
| `Fields.cs` | ~230 行 | FM26/FM27 内存布局与字段偏移、属性/位置/职员属性表、Deal 常量 | `Layouts/ExecutionLayout.cs`、`LayoutConsistency`、`UpstreamLayoutScope`（反射应用 ScoutMind 布局） |
| `Host.cs` | 17 行 | 日志钩子与宿主标识（plugin / scanner） | `FMSuperScoutDumpProvider` 替换 `Host.Info/Warn/Error` 收集诊断 |
| `Json.cs` | 95 行 | 无依赖 JSON 写入器（流式、UTF-8、原子关闭） | 仅被 `Dumper.WriteJson` 使用 |
| `MemScan.cs` | 119 行 | 平台无关的类型化读取、FM 字符串（嵌套/间接）、模块边界、自身缓冲区登记 | 被 `Dumper`、`MemScan.Win`、`ScoutMind.FMReader.Probes` 使用 |
| `MemScan.Win.cs` | 391 行 | `GameProcess`、`ReadProcessMemory`、区域枚举、模块定位、类偏移识别、镜像缓存、快照 | `FmProcessBridge.OpenSelected`、`WinMemorySource`、`Probes`、`Discovery` |

## 2. 逐文件审计

### 2.1 `Dumper.cs`

**主要数据结构**

- 静态扫描状态：`F`（当前 `Fields`）、`VersionOk`、`GameVersion`、`GameDate`、`MyClub`、`ManagerName`、`HumanManagers`、`DiagMyTeam`、`PhaseLog`、`MultiClub`。
- `ScanLocal`：每个并行 worker 私有的 `Players`/`Staff`/`OffsetHist`/`AllOffHist`/`Managers`/`PersonToUid`/`ClubObjs`，扫描结束后合并，避免锁竞争。
- `Person`：UID、姓名、国籍、CA/PA、合同、身价、位置、属性、俱乐部/母队、`TransferTo/TransferFrom/TransferDate`（Deal Table 结果）。

**关键方法**

| 方法 | 作用 |
| --- | --- |
| `TryDump(GameProcess)` | 进程级命名互斥量 `Local\FMSuperScout-dump`，保证同一时刻只有一次 dump；被占用返回 `false` |
| `DumpAll` | 先 live 扫描；若不可读区域 >10% 自动重试一次 VA 快照（`PssCaptureSnapshot`） |
| `DumpCore` | 主流程：`DetectGameVersion` → 并行区段扫描 → 对象归类 → 球员/职员解析 → 俱乐部/阵容归属 → `ScanAgreedTransfers` → `FindGameDate` → `WriteJson` / `WriteDiag` |
| `ReadPlayer` / `ReadStaff` | 按 `Fields` 偏移读取属性、合同、身价、位置、隐藏属性 |
| `PickSquad` | 同一球员出现在多个 club 时判定租借/所有权（`MultiClub`） |
| `ScanAgreedTransfers` | Deal Table 形状扫描：`person`、`to_team`、`from_team`、`0xFFFFFFFF`、`0x076C0001`、状态字节 `0x13`；只取最早生效日期 |
| `DetectGameVersion` | 由 `game_plugin.dll` 版本选 `Fields`；`VersionOk` 判定布局是否与钉住版本一致 |
| `WriteJson` | `.tmp` 写出后 `File.Move(tmp, path, true)` 原子替换 |
| `WriteStatus` / `WriteError` | `status.json` 原子写入，供上层轮询 |
| `WriteDiag` | 输出 `diagnostics.txt`，含 class 直方图、repin 提示、样本 |

**与 ScoutMind 的调用关系**

`FMSuperScoutMemoryEngine.ScanCoreAsync` → 布局/闸门/注册表三重判决 → `UpstreamLayoutScope.Apply(layout)`（反射覆盖 `Fields.FM27` 的实例属性）→ `FMSuperScoutDumpProvider.ReadAsync` → `Dumper.TryDump` → 读取 `dump.json` → `UpstreamDumpMapper.Map`。

**版本差异（1.7.3 → 1.7.4）**

1. `VersionOk = layout != null && F.IsVerified(minor)`（取代 `minor == F.SupportedMinor`）。
2. `WriteJson` 末尾的 `File.Move` 改为 `ReplaceWithRetry(tmp, path)`：`UnauthorizedAccessException` / `IOException` 时最多 12 次、`Sleep(min(250*i, 2000))`（约 15 秒），首次失败记警告，最终失败抛出包含文件名、目录与处置建议的 `IOException`。
3. diagnostics 中 repin 提示文案改为 `VerifiedMinors`。

**缺口与风险**

- 仅读取 `0x13`（agreed）；`0x14`（completed）、`0x0F`（rejected）不导出，历史转会无法从该表获得 → 与 ScoutMind 现状一致（BLOCKED）。
- `DEAL_DATE`（`+0x44`）是生效日期，不是签约日期；金额 `+0x20` 上游明确标为不可靠，未导出。
- `Dumper` 使用静态状态；ScoutMind 通过 `_scanGate` + `TryDump` 命名互斥量双重保护，但仍要求同一进程内串行扫描。
- 静态 `BufPool`（8×32 MB）跨扫描复用，依赖串行保证安全。

### 2.2 `Fields.cs`

**职责**：每版本布局；`OBJ_DUNI`、动态类偏移（`PLAYER_OFFSET` 0x288、`PLAYER_STAFF_OFFSET` 0x380、`STAFF_OFFSET` 0x100、`HUMAN_MANAGER_OFFSET` 0x440/0x450）、球员/职员/合同/俱乐部/球队/Deal 字段；属性、位置、职员属性键表。

**数据结构**：`Fields` 可克隆（`With`），`FM26` 为基线，`FM27 = FM26.With(...)`；`All = { FM27, FM26 }`；`ForVersion(major)`。

**ScoutMind 使用方式**

- `LayoutConsistency.Compare` 逐字段比较 ScoutMind 执行布局与 `Fields.FM27`。
- `UpstreamLayoutScope.Apply` 用反射把 ScoutMind 布局偏移写入 `Fields.FM27` 实例属性（字段名即 `PERO_*` 等）。
- `ScoutMind.FMReader.Probes` 直接使用 `Fields.FM27` 的偏移。

**版本差异（1.7.3 → 1.7.4）**

- `SupportedMinor`（int）→ `VerifiedMinors`（int[]）+ `SupportedMinor`（取数组末位）+ `IsVerified(minor)`。
- FM27：`VerifiedMinors = { 0, 1 }`（1.7.4 在 FM 27.1 上复核，全部字段偏移不变）。

**缺口与风险**

- 上游声明 27.1 可验证，但 ScoutMind 的授权仍由 `VersionGate`/`CompatibilityRegistry` 按构建号判定；两者不可混为一谈。
- `SupportedVersion` 在本仓库升级后会变为 `27.1`（写入 dump `meta.supportedVersion`），属于事实修正，不改变偏移。
- 若未来出现 27.2，`IsVerified` 返回 `false`，dump 会明确 `versionOk=false`，ScoutMind 仍需拒绝未登记构建。

### 2.3 `Host.cs`

仅三个日志委托 + `Kind`/`Version`。ScoutMind 在 `FMSuperScoutDumpProvider` 中临时替换委托收集日志，`finally` 恢复；`Host.Kind = "scoutmind-scanner"`，`Host.Version = ReaderIdentity.Version`。无版本差异、无风险。

### 2.4 `Json.cs`

流式 `JsonWriter`：1 MB `StreamWriter` + 64 KB `StringBuilder`，`Val(string)` 转义控制字符，数值使用 InvariantCulture，`Close()` 落盘，`Dispose()` 兜底释放句柄（防止 mid-write 异常导致 `.tmp` 长期被占用）。

风险：`Key()` 不转义键名（键均为常量，可控）；`Val(double)` 只输出有限值。无版本差异。

### 2.5 `MemScan.cs`

平台无关层：`ScanRegions`、模块基址、`OwnBuffers`（避免扫描到自身缓冲）、`ReadBlock`/`Ptr`/`U32` 等类型化读取、`NestedString`/`IndirectString`/`CStr`。所有读取失败返回 0/null，不抛异常、不解引用野指针。

风险：`CStr` 用 `stackalloc` 并在返回前清零（Mac 场景需要）；Windows 无风险。无版本差异。

### 2.6 `MemScan.Win.cs`

**职责**

- `GameProcess`：`OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION)`；快照路径额外申请 `PROCESS_DUP_HANDLE | PROCESS_CREATE_PROCESS`。
- `TrySnapshot`：`PssCaptureSnapshot(PSS_CAPTURE_VA_CLONE)` → `PssQuerySnapshot` → 读克隆；失败回退 live。
- `ReleaseSnapshot`：释放克隆与快照句柄。
- `BuildRegions`：`VirtualQueryEx` 枚举 `MEM_COMMIT + MEM_PRIVATE + PAGE_READWRITE/WRITECOPY`，跳过 `PAGE_GUARD/NOACCESS` 与 >512 MB 区段。
- `FindModules`：定位 `GameAssembly.dll`、`game_plugin.dll`。
- `CacheImage`：缓存模块镜像（复用 `_gpPool`/`_gaPool`；内存紧张时降级为逐次 RPM）。
- `Classify`：通过 `meta+4` 的动态偏移识别 Player/Staff/HumanManager/Club。
- `ReadRaw`：`ReadProcessMemory`，失败返回 false（crash-safe）。
- `GameVersionInfo`：读 `game_plugin.dll` 的 FileVersion。

**与 ScoutMind 的调用关系**

- `FmProcessBridge.OpenSelected` 调 `GameProcess.Open`。
- `WinMemorySource` 实现 ScoutMind `IMemorySource`，复用 `MemScan` 的读取/字符串能力。
- `Probes`/`Discovery` 复用 `GameProcess`、`MemScan` 类型。
- 只读：全文件只有 `OpenProcess/ReadProcessMemory/VirtualQueryEx/PssCaptureSnapshot`，没有任何写内存 API。

**风险**

- `PssCaptureSnapshot` 会额外占用 commit 内存并让 FM 写时复制变慢，仅在 live 读取失败率 >10% 时触发；ScoutMind 的超时（默认 10 分钟）需要覆盖快照路径。
- 模块镜像缓存约 550 MB；ScoutMind 读取器与 FM 同时运行，低内存机器需依赖上游降级逻辑。

## 3. 复用结论

- 六个文件全部保留，不重写内存读取内核。
- 本次只选择性同步 1.7.4 的 `Fields.VerifiedMinors` 与 `Dumper.ReplaceWithRetry`；`OutDir` 本地补丁继续保留。
- 未纳入上游：`app/`、`scanner/Program.cs`、`mac/`、`plugin/`、`installer/`、`stats/`、上游 UI 与本地数据库结构（与任务书第四节一致）。
- ScoutMind 的版本闸门、布局验证、协议映射、存档隔离、身份治理均保持自有实现。
