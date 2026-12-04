# 同步安全（V4.5.7）

## 1. 唯一判定来源

- 兼容性状态：后端 `build_compatibility.describe`。
- 可同步：`/data-hub/status` 的 `save.can_sync`。
- 前端不自行推断兼容性，只展示 `compatibility_state` / `compatibility_detail`。

## 2. `can_sync` 计算

```python
compatibility_ready = (detail["state"] == "COMPATIBLE") or build_id is None
can_sync = game.running and compatibility_ready and no_open_identity_conflicts
```

- 构建号缺失：保持旧行为（不因缺失而误判不支持）。
- 构建号存在但任何非 `COMPATIBLE` 状态：`can_sync=false`。

## 3. 各状态下允许的操作

| 状态 | 展示游戏/构建 | 选择存档 | 扫描导入 | 写正式库 | AI 学习 |
|---|---|---|---|---|---|
| `UNKNOWN`（无构建号） | 是 | 是 | 旧行为 | 旧行为 | 旧行为 |
| `DETECTED` | 是 | 否（提示验证中） | 否 | 否 | 否 |
| `PENDING_VALIDATION` | 是 | 否 | 否 | 否 | 否 |
| `VALIDATING` | 是 | 否 | 否 | 否 | 否 |
| `COMPATIBLE` | 是 | 是 | 是 | 是 | 是 |
| `PARTIALLY_COMPATIBLE` | 是 | 否 | 否 | 否 | 否 |
| `INCOMPATIBLE` | 是 | 否 | 否 | 否 | 否 |
| `VALIDATION_FAILED` | 是 | 否 | 否 | 否 | 否 |
| `BLOCKED` | 是 | 否 | 否 | 否 | 否 |

## 4. 数据保护

- 验证失败不删除、不清空任何业务表。
- 验证报告与覆盖清单是独立文件，写入失败不影响数据库。
- 扫描导入仍走既有引擎：检测、修复、去重、验证、审计。
- 重复导入不会产生重复球员/转会（既有 `duplicate` 逻辑）。
- 未验证构建不会触发导入，因此不会污染历史数据库，也不会让 AI 学习错误数据。
- 不修改 FM27 原始存档；读取器只读进程内存与存档文件。
- 不修改球员/俱乐部/转会/货币/游戏日期等既有模块。

## 5. 前端按钮行为

- `!can_sync` → 按钮 disabled。
- 点击时按状态给出不同提示（见 `validation-architecture.md` 与 `DataView.vue`）：
  - 验证中：`正在验证当前游戏版本，请稍候`
  - 待验证：自动触发验证并提示
  - 不兼容/失败：展示真实原因
- 不再统一显示“请等待兼容性更新”。

## 6. 并发与中断

- 扫描任务与验证任务互不复用状态机；扫描仍在 `live_scan`，验证在 `build_compatibility`。
- 同一构建验证去重；不同构建可并行，但每个任务独立写自己的报告/覆盖条目。
- 应用退出时后台线程为 daemon，不会阻塞进程退出。
- 验证超时（180 秒）返回 `VALIDATION_FAILED`，可通过再次点击重试。
