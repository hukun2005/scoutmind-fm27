# 存档身份恢复（V4.5.7）

## 1. 现象与真实原因

截图：`当前存档：我的 FM27 存档 — 待确认`。

`待确认` 对应 `save.identity_status != "verified"`。但本项目里**身份确认不是自动发生的**：

```
发现存档 → 读取构建号 → 验证兼容性 → 读取存档身份 → 比对历史 → 确认身份 → 开放同步
```

旧实现中：

1. `/data-hub/status` 在兼容性 `unsupported` 时返回 `can_sync=false`。
2. 前端“同步游戏数据”按钮据此禁用。
3. 用户无法选择 `.fm` 文件，`live_scan._ensure_identity` 永远不会执行。
4. 所以身份一直停在初始状态。

**“待确认”是兼容性阻断的下游结果，不是指纹冲突或数据库损坏。**

## 2. 身份确认的既有机制（复用，不重写）

- `services/save_identity.py`：登记、验证、冲突检测、审计事件。
- `live_scan._ensure_identity`：
  - 已有 verified 身份 → 直接复用。
  - 用户选择存档文件 → 调用读取器 `save-identity --json`。
  - 指纹必须以 `si:v1:` 开头且 `kind != unresolved`。
  - 证据只接受 `SAVE_FILE_METADATA` / `SAVE_FILE_HASH` / `SAVE_FILE_HEADER` 且必须有 hash。
  - `register_identity` + `verify_identity` 写入人工确认依据。
- 指纹只由强证据（游戏内 Save ID / World ID / 存档文件稳定元数据）生成；名称、日期、俱乐部不进入指纹。

## 3. 修复后的恢复流程

1. 兼容性通过（`COMPATIBLE`）。
2. `/status` 返回 `can_sync=true`。
3. 前端检测到 `recognized=false` → 弹出“选择当前存档”。
4. 用户确认后调用 `POST /data-hub/live-scan?save_file=...`。
5. 后端先 `_ensure_identity` 登记并人工确认，再启动扫描导入。
6. 成功后 `identity_status=verified`，页面显示“已识别”。

## 4. 不同兼容性状态下的身份行为

| 兼容性状态 | 允许读身份 | 允许写正式库 | 说明 |
|---|---|---|---|
| `COMPATIBLE` | 是 | 是 | 完整流程 |
| `VALIDATING` / `PENDING_VALIDATION` | 可展示已识别信息 | 否 | 按钮提示“正在验证”，不写正式数据 |
| `PARTIALLY_COMPATIBLE` | 可读 | 否（当前版本不开放完整同步） | 只展示状态，不开放同步按钮 |
| `INCOMPATIBLE` / `BLOCKED` | 可展示 | 否 | 明确原因，不允许绕过 |

## 5. 防止错误确认

- 禁止仅凭存档名称、文件名、游戏日期、俱乐部名称确认身份。
- 继续使用 `identity_fingerprint` 与 `identity_version` 唯一约束。
- 指纹不一致时保留 `PENDING` 并说明原因，不自动合并历史存档。
- 历史存档保持 `identity_status='unknown'` + `LEGACY_UNVERIFIED`，不冒充已验证。

## 6. 多存档隔离

- 所有查询以 `fm_save_id` 隔离（球员、俱乐部、转会、快照、身份冲突）。
- 切换存档后重新走“选择文件 → 指纹比对”流程。
- 相同日期、相同俱乐部名称的不同存档不会因为弱证据被合并。

## 7. 验收要点

- 兼容性通过后，首次同步必须出现存档选择对话框。
- 选择后 `save_identities` 出现一条 verified 记录，`fingerprint` 以 `si:v1:` 开头。
- 再次进入页面显示“已识别”，不再要求重复确认。
- 若读取器无法建立指纹，界面保留“待确认”并显示具体原因，而不是静默写入。
