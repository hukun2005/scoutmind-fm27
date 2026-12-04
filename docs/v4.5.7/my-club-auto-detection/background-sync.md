# 后台同步机制（V4.5.7）

## 1. 触发方式

- 复用现有 `POST /data-hub/live-scan` 被动同步，不新增高频轮询；
- 后台扫描任务由现有 Worker 执行，游戏退出/应用关闭时随任务生命周期停止；
- 扫描前先过兼容性门禁（`VersionGate` + 覆盖清单）；
- 扫描完成后导入真实 dump，自动更新本队、经理任期、阵容归属。

## 2. 一次同步的顺序

```
兼容性检查
→ save-identity（存档指纹/证据）
→ ScoutMind.LiveReader.exe scan
→ AutomaticDataImportEngine.run(dump.json)
   → 俱乐部/球员/阵容归属
   → 经理证据 + 经理任期
   → 阵容诊断
→ 前端读取 /squad/club、/squad/overview、/club-context
```

## 3. 变化检测

- 存档：`save_identity` 指纹；不同存档独立 `fm_save_id`；
- 经理/俱乐部：`manager_career_spells` 区间；俱乐部变化会关闭旧区间、开启新区间；
- 阵容：`squad_assignments` 按 `(save, player, source)` 更新，不重复插入；
- 数据版本：`context_version` / `data_version`，旧任务结果不能覆盖新上下文。

## 4. 幂等与去重

真实验收：

- 同一 dump 两次导入：球员 57,066、阵容归属 49,548 不变；
- 重复阵容归属分组 0；
- 经理任期保持 1 条；
- 转会记录 0 条（该 dump 不提供）。

## 5. 游戏影响

- 只读进程内存，不写游戏存档；
- 不模拟鼠标/键盘，不切换游戏页面；
- 扫描约 8–10 秒（真实样本），导入在 ScoutMind 后端进程内完成；
- 游戏关闭后不会继续读取。

## 6. 构建号回写

`live_scan._ensure_identity` 在身份登记后把读取器检测到的 `game_build` 写回
`fm_saves.game_build`，使 `club_context.compatibility_status` 能反映当前构建的兼容性。
