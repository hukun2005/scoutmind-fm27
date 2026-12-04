# 兼容性登记表（V4.5.7）

## 1. 三份配置与一个运行期文件

| 位置 | 作用 | 是否可被自动修改 |
|---|---|---|
| `config/compatibility.json` | 读取器 exe 同目录的严格闸门清单 | 否（安装包静态文件） |
| `live-reader/ScoutMind.FMReader/Versioning/verified-versions.json` | 引擎闸门（嵌入资源） | 否 |
| `live-reader/ScoutMind.FMReader/Versioning/compatibility-registry.json` | 字段级证据（嵌入资源） | 否 |
| `<data_dir>/compatibility-overlay.json` | **本机自动验证结论** | 是（仅 `validate-build` 通过时原子写入） |

静态清单只放人工核对过的构建；自动验证结论全部落在运行期覆盖清单，避免污染安装包。

## 2. 数据库登记

`reader_compatibility` 表（`backend/app/models.py::ReaderCompatibility`）：

| 字段 | 含义 |
|---|---|
| `app_id` | `4530370` |
| `build_id` | Steam 构建号 |
| `plugin_version` | 验证时的插件版本 |
| `status` | `verified` / `candidate` |
| `notes` | 验证规则版本、读取器版本、结论摘要 |
| `verified_at` | 登记时间 |

写入规则（`build_compatibility._upsert_verified`）：

- 只有 `verdict=compatible` **且** 读取器 `overlay_written=true` 才登记。
- 已存在 `verified` 记录时不降级、不覆盖，只补空字段。
- 失败报告只落盘（`compatibility-reports/<build>.json`），不写登记表、不清空历史数据。
- 并发：后台任务按构建号去重（`_jobs` + `_cancel_events`），同一构建只有一个线程执行验证。

## 3. 运行期覆盖清单结构

```json
{
  "schemaVersion": 1,
  "entries": [
    {
      "build": "26797085",
      "appId": "4530370",
      "layout": "FM27_1",
      "pluginVersion": "27.1.0+2505117",
      "status": "verified",
      "verifiedFields": ["PERO_FIRST_NAME", "..."],
      "readerVersion": "0.1.0",
      "validationRulesVersion": "1",
      "verifiedAt": "2026-12-04T12:00:00Z",
      "evidence": ["..."],
      "note": "..."
    }
  ]
}
```

插件版本以 DLL 的 `ProductVersion` 为准（例如 `27.1.1+2511875`），不能使用只有 `27.1.1` 的
`FileVersion`，否则同一构建会在闸门处被误判为插件版本不符。

读取器四处消费同一文件：

- `VersionGate.LoadEmbedded()` 合并 `VerifiedGateEntries()`。
- `CompatibilityRegistry.LoadEmbedded()` 合并 `VerifiedRegistrations()`。
- `LayoutResolver.Resolve()` 通过 `TryResolveLayout()` 解析布局名。
- `Cli.MergeRuntimeCompatibility()` 把 verified 条目合并进 `CompatibilityService` 的严格清单，
  否则 `status` / `scan` 仍会按静态 `compatibility.json` 判定为不支持。

后端在启动 `validate-build` 与 `scan` 子进程时都设置同一个 `SCOUTMIND_COMPAT_OVERLAY`
（默认 `<data_dir>/compatibility-overlay.json`），保证“验证通过的进程”和“扫描的进程”看到同一份结论。

## 4. 验证规则版本

- 读取器：`BuildValidator.RulesVersion = "1"`，写入覆盖清单。
- 后端：`VALIDATION_RULES_VERSION = "1"`，写入验证报告。
- 规则变化时必须提升版本，并视为旧结论失效：
  - 报告缺少当前规则版本 → 状态回到 `PENDING_VALIDATION`。
  - 读取器版本变化不自动继承旧结论；当前实现以报告/覆盖清单的 `readerVersion` 记录来源，
    后续可通过比较版本触发重验（见 `known-limitations.md`）。

## 5. 状态与登记的对应

| 状态 | 登记表 | 覆盖清单 | 是否允许同步 |
|---|---|---|---|
| `COMPATIBLE` | verified | verified | 是 |
| `PENDING_VALIDATION` | 无 / candidate | 无 | 否 |
| `PARTIALLY_COMPATIBLE` | 无 | 无 | 否（只同步已验证类型，当前版本不开放完整同步） |
| `INCOMPATIBLE` | 无 | 无 | 否 |
| `VALIDATION_FAILED` | 无 | 无 | 否 |
| `BLOCKED` | 无 | 无 | 否 |

## 6. 禁止事项

- 禁止把未知构建直接写入 `verified`。
- 禁止把相近版本当作兼容版本。
- 禁止通过跳过验证消除提示。
- 禁止用模拟结果冒充真实 FM27 验证。
- 禁止自动覆盖已有更高等级的登记记录。
