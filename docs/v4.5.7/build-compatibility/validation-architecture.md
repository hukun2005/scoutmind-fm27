# 自动兼容性验证架构（V4.5.7）

## 1. 目标

- 识别到未登记构建时，自动执行真实读取验证，而不是直接加白名单。
- 只有验证通过才登记；失败必须保护现有数据。
- 验证不写入游戏内存、不修改 FM27 原始存档、不干扰正常游戏。

## 2. 调用链

```
前端 DataView.loadHubStatus
  → GET /api/v1/data-hub/status
      → build_compatibility.describe(db, build_id)
      → state=DETECTED, needs_validation=true
  → POST /api/v1/data-hub/compatibility/validate
      → build_compatibility.start_validation(build)
      → 后台线程执行 ScoutMind.LiveReader.exe validate-build --build <id> --json
          → BuildValidator.ValidateAsync
              → GameBuildDetector（进程/安装/插件）
              → LayoutResolver.Resolve / ResolveByPluginVersion
              → FMSuperScoutMemoryEngine.DiagnoseAsync(ct, candidateLayout)
              → 结构化探测（player/club/team/contract/position/nation/integrity/execution_layout）
              → verdict
              → 通过：CompatibilityOverlay.WriteEntry（原子）
          → 后端读取报告，落盘 compatibility-reports/<build>.json
          → verdict=compatible 且 overlay_written=true → 写 reader_compatibility
  → 前端轮询 GET /api/v1/data-hub/compatibility/validate
  → 完成后刷新 GET /status → COMPATIBLE / can_sync=true
```

## 3. 验证项与判定

| 检查 | 来源 | 失败后果 |
|---|---|---|
| 构建识别 | `GameBuildDetector` | `validation_failed` |
| 构建一致性 | `expectedBuild` vs 实际值 | `validation_failed`（`build_mismatch`） |
| 候选布局 | 覆盖清单 → 静态解析 → 插件主次版本 | `validation_failed`（`unsupported_layout`） |
| 游戏进程 | `ProcessId` | `validation_failed`（`game_not_running`） |
| 球员读取 | `player` 探测，样本 ≥ 20 | `incompatible` / `validation_failed` |
| 执行布局一致 | `execution_layout` | `incompatible` |
| 球员唯一 ID | `integrity` | `incompatible` |
| 俱乐部/合同/球队/位置/国籍 | 对应探测 | 记录失败项，降级为 `partially_compatible` |

结论规则：

- **compatible**：核心检查（球员、执行布局、身份完整性）通过，且所有阻塞探测 `Passed`。
- **partially_compatible**：基础读取通过，但部分阻塞探测未全部通过；不登记、不开放完整同步。
- **incompatible**：核心结构失败（布局/球员/身份）。
- **validation_failed**：进程未运行、样本不足、构建不一致、读取器异常、超时。

转会记录与游戏日期明确列为 `inconclusive`：本次自动验证**不宣称**转会数据兼容。

## 4. 字段基线

自动验证通过后，覆盖清单写入的 `verifiedFields` 来自**同布局的已人工核对基线**
（例如 FM27_1 → 26620374 的 11 个闸门字段），而不是凭空生成。

理由：

- 字段偏移由布局决定；新构建使用同一布局意味着同一组偏移。
- 但结论不是“继承”：`validate-build` 已在新构建上重跑结构探测，只有全部阻塞项通过才写入。
- 字段级“与游戏界面逐项一致”仍需人工核对，见 `known-limitations.md`。

## 5. 安全与并发

- 后台任务按构建号去重；同一构建不会并发写覆盖清单或登记表。
- 覆盖清单写入使用“临时文件 + `File.Move(overwrite)`”，不会留下半个 JSON。
- 验证只读内存（`ReadProcessMemory`），不写游戏、不改存档。
- 任务可取消（`cancel_validation` 设置 `threading.Event`），应用退出时线程为 daemon。
- 后端 180 秒超时；读取器自身仍有诊断超时保护。
- 失败只写报告文件，不影响 `players/clubs/transfers/snapshots` 等业务表。

## 6. 未来构建

- 新构建首次出现即进入 `DETECTED`，前端自动触发验证。
- 规则版本或读取器版本变化时可要求重验（当前实现记录版本，重验策略见限制说明）。
- 不要求用户手动提交版本信息或修改任何白名单。
