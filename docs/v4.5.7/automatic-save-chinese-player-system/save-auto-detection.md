# 存档自动发现与读取

## 1. 触发链路

```
FM27 Process Detected            live_scan / save_watch 探测 fm.exe
Save Loaded                      save_discovery 找到 *.fm（Documents 与 OneDrive 两处）
Save Identity Resolved           reader save-identity → si:v1 指纹 + 证据
Compatibility Checked            build 26797085 + 插件 27.1.1（compatibility-overlay）
Save Reader Started              ScoutMind.LiveReader.exe scan
Manager Resolved                 meta.manager / managerUid
Club Resolved                    meta.myClub / myClubUid
Squad Imported                   players + teamType → squad_assignments
Player Database Updated          增量 upsert（save_local_uid 唯一）
Chinese Name Resolved            Player.name_zh（游戏数据）
Current Club Updated             club / ownerClub / loan_records
MyClubContext Ready              services/club_context.py
```

实现位置：`backend/app/datahub/live_scan.py`、`backend/app/datahub/auto_scan.py`、
`backend/app/services/save_watch_runtime.py`、`backend/app/services/save_discovery.py`、
`backend/app/services/save_snapshot.py`。

## 2. 存档身份

- 身份不以文件名判断；使用读取器返回的 `si:v1:` 指纹（文件头 + 元数据 + 哈希）。
- 指纹登记在 `save_identities`，并通过 `SaveIdentityVerifyIn` 人工确认。
- 扫描时读取器检测到的真实构建号写回 `fm_saves.game_build`（V4.5.7 前一轮实现）。

## 3. 不干扰游戏

- 只读：读取器只读取 FM27 进程内存与存档文件，不写回存档。
- 不切换页面、不模拟鼠标、不打开菜单。
- 扫描在独立进程 + 后台线程中执行，前端轮询状态。

## 4. 自动触发（无需再点「同步游戏数据」）

`backend/app/datahub/auto_scan.py` 是只读监督器，随后端启动（桌面安装版默认开启，
源码/测试进程默认关闭，可用 `SCOUTMIND_AUTO_SCAN=1/0` 覆盖），每 20 秒检查一次：

| 触发条件 | 行为 |
|---|---|
| 检测到 `fm.exe` 启动（进程号变化） | 自动扫描一次；存档尚未载入时按 60/120/300 秒退避重试 |
| 最新存档文件大小/写入时间变化（用户保存过） | 重新扫描并增量导入 |
| 同一进程 + 同一存档且已成功扫描过 | 跳过，不重复读内存 |
| 读取器报告构建未验证、读取器缺失等永久失败 | 停止重试，直到游戏/存档指纹变化 |
| 存档文件稳定指纹与已确认身份不一致 | 进入 `awaiting_confirmation`，绝不猜测 |

状态可通过 `GET /api/v1/data-hub/auto-scan` 查询，数据中心会展示“自动同步：…”提示。
去重状态写入 `<data_dir>/auto-scan-state.json`，后端重启后不会重复扫描同一份数据。

自动触发的导入额外带存档隔离保护：若读取器 dump 的 `meta.myClub` 与当前存档本队不一致，
扫描结果会被拒绝导入（`live_scan` 的 `trigger="auto"` 路径），避免切换存档后数据串档。
手动「同步游戏数据」保持原有行为，由用户显式确认。

### 边界

- 读取器未提供 `meta.myClub` 时无法做本队比对（本次真实 dump 即如此），此时只依赖
  “已确认存档的卷序列号 + FileId 指纹”这一层保护。
- 在游戏内切换到另一份存档**且未保存**时，文件层没有变化信号；自动扫描会保持上一次结果，
  用户可手动同步确认。该限制记录在 `known-limitations.md`。

## 5. 真实环境记录

- 2026-12-04：FM27 27.1.1（build 26797085）运行中，读取器产出 dump.json（121 MB，57,081 球员）。
- 本轮未模拟“游戏退出 / 重新启动 / 切换存档”的真实操作；这些路径由既有自动化测试覆盖，
  真实端到端验证状态见 `build-26797085-compatibility.md` 与 `known-limitations.md`。
