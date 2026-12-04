# Build 26797085 未登记根因分析（V4.5.7）

## 1. 结论

截图中的三条信息来自同一因果链：

```
Steam 清单读到 buildid=26797085
  → 后端 reader_compatibility 表没有该构建
  → /data-hub/status 返回 compatibility=unsupported
  → save.can_sync=false
  → 前端不会进入“选择当前存档 → 登记身份”的分支
  → 存档一直显示“待确认”
```

因此：

| 问题 | 判定 |
|---|---|
| 构建号解析 | 没有解析错误。`26797085` 是 `appmanifest_4530370.acf` 的 `buildid`，纯数字，格式有效。 |
| 兼容性登记 | 确实未登记。仓库内三份兼容配置与数据库种子都只有 `26577676`、`26620374`。 |
| 读取器是否支持 | 静态结论是“拒绝”：闸门、注册表、布局解析器都没有该构建，`scan` 会以退出码 3 拒绝。 |
| 存档身份 | 不是独立故障，是兼容性阻断的后果。 |

根因分类：**BUILD_NOT_REGISTERED + COMPATIBILITY_UNVERIFIED**，并伴随
**SAVE_IDENTITY_UNCONFIRMED（由前两者导致）**。不是 `BUILD_PARSE_ERROR`，也不是
`CACHE_STALE` 或 `DATABASE_STATE_ERROR`。

## 2. 代码调用链与证据

### 2.1 后端状态接口

1. `backend/app/api/routes_datahub.py::data_hub_status`
   - `build_id = game_raw.build_id or identity.game_build`
   - 旧实现 `_compatibility(db, build_id)` 只做全表精确匹配：
     - 没有匹配行 → `{"status": "unsupported", "message": "尚未登记构建 {build_id} 的兼容性，请等待兼容性更新"}`
   - `can_sync = running and compatibility != "unsupported" and no conflicts`
2. 兼容表唯一写入点是 `backend/app/main.py::_READER_COMPATIBILITY_SEED`
   - `26577676`（candidate）
   - `26620374`（verified）
3. 全仓库检索 `26797085`：**零命中**（后端、读取器、配置、测试、文档均无）。

### 2.2 读取器闸门（两道）

1. `live-reader/ScoutMind.Reader/CompatibilityService.cs`
   - 读取 exe 同目录 `compatibility.json`（`Cli.ResolveManifestPath`）。
   - `Evaluate` 要求 `appId + buildId + pluginProductVersion` 精确命中 `verified` 条目。
   - 未命中返回 `Rejected`，`scan` 退出码 3。
   - `config/compatibility.json` 只有 `26577676`、`26620374`。
2. `live-reader/ScoutMind.FMReader/Versioning/VersionGate.cs`
   - 读取嵌入资源 `verified-versions.json`；未命中构建返回 `Candidate` 并拒绝。
3. `live-reader/ScoutMind.FMReader/Layouts/LayoutResolver.cs`
   - 硬编码 `26577676→FM27_0`、`26620374→FM27_1`；未知构建返回 `null`，引擎拒绝。

### 2.3 为什么存档是“待确认”

- `identity_status != "verified"` 时 `recognized=false`。
- 身份验证只在 `live_scan._ensure_identity` 中发生，前提是用户点击“同步游戏数据”并选择 `.fm` 文件。
- 但按钮在 `compatibility=unsupported` 时被后端 `can_sync=false` 禁用，用户无法进入该流程。
- 所以“待确认”不是身份算法失败，而是**流程根本没有机会执行**。

## 3. 为什么不能直接加白名单

- `VersionGate` / `CompatibilityService` / `LayoutResolver` 是三道独立的硬闸门；只改数据库会让
  前端显示“支持”，但读取器仍然拒绝扫描，产生更严重的“界面与真实能力不一致”。
- 只改 `LayoutResolver` 会用未经核对的内存偏移读取新构建，可能产生错误数据并写入正式库。
- 因此修复必须同时满足：真实读验证、写入运行期覆盖清单、后端登记、前端状态一致。

## 4. 修复后的判定路径

```
DETECTED（识别到 26797085，但未验证）
  → 前端自动调用 POST /data-hub/compatibility/validate
  → 读取器 validate-build 在候选布局上重跑结构化探测
  → 全部阻塞项通过 → 原子写 compatibility-overlay.json（status=verified）
  → 后端登记 reader_compatibility（status=verified）
  → /data-hub/status 返回 COMPATIBLE、can_sync=true
  → 用户选择当前存档 → 登记并确认身份 → 正常同步
```

验证失败时停留在 `INCOMPATIBLE` / `VALIDATION_FAILED` / `PARTIALLY_COMPATIBLE`，
`can_sync` 保持 `false`，不会写入正式库。

## 5. 复现与证据命令

```powershell
# 1) 确认构建号来源
Select-String -Path "<Steam>\steamapps\appmanifest_4530370.acf" -Pattern buildid

# 2) 确认静态配置没有该构建
Select-String -Path config\compatibility.json,live-reader\ScoutMind.FMReader\Versioning\*.json -Pattern 26797085

# 3) 确认读取器当前会拒绝
ScoutMind.LiveReader.exe status --json

# 4) 修复后：自动验证
ScoutMind.LiveReader.exe validate-build --build 26797085 --json
```
