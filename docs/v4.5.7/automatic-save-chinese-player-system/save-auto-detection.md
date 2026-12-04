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

实现位置：`backend/app/datahub/live_scan.py`、`backend/app/services/save_watch_runtime.py`、
`backend/app/services/save_discovery.py`、`backend/app/services/save_snapshot.py`。

## 2. 存档身份

- 身份不以文件名判断；使用读取器返回的 `si:v1:` 指纹（文件头 + 元数据 + 哈希）。
- 指纹登记在 `save_identities`，并通过 `SaveIdentityVerifyIn` 人工确认。
- 扫描时读取器检测到的真实构建号写回 `fm_saves.game_build`（V4.5.7 前一轮实现）。

## 3. 不干扰游戏

- 只读：读取器只读取 FM27 进程内存与存档文件，不写回存档。
- 不切换页面、不模拟鼠标、不打开菜单。
- 扫描在独立进程 + 后台线程中执行，前端轮询状态。

## 4. 真实环境记录

- 2026-12-04：FM27 27.1.1（build 26797085）运行中，读取器产出 dump.json（121 MB，57,081 球员）。
- 本轮未模拟“游戏退出 / 重新启动 / 切换存档”的真实操作；这些路径由既有自动化测试覆盖，
  真实端到端验证状态见 `build-26797085-compatibility.md` 与 `known-limitations.md`。
