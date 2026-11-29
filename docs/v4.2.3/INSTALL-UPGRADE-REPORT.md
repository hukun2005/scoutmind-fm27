# V4.2.3 Windows 安装与升级验收报告

> 产物：`release/ScoutMind-FM27-Setup-x64.exe`
> 交付目录：`C:\Users\hukun\Desktop\安装包`
> 版本：desktop `4.2.4`（本次从 `1.0.0` 上移，用于覆盖升级识别）

## 1. 构建链路

`scripts/build-installer.ps1`：

1. `frontend`: `vue-tsc --noEmit && vite build` → `frontend/dist`
2. `PyInstaller`: `desktop-shell/main.py` → `backend-dist/ScoutMindFM27`（本地服务，无需用户安装 Python）
3. `release-assets/live-reader`：由 `scripts/publish-windows.ps1` 从本仓库源码 `dotnet publish`
   生成 `ScoutMind.LiveReader.exe` / `ScoutMind.Agent.exe`（自包含单文件 win-x64）
4. `electron-builder --win nsis` → `release/ScoutMind-FM27-Setup-x64.exe`

本轮实际执行：`publish-windows.ps1 -OutputRoot release-assets/live-reader`（EXIT=0），随后
`build-installer.ps1`（EXIT=0）。

## 2. 产物信息

| 项目 | 值 |
|---|---|
| 安装包 | `ScoutMind-FM27-Setup-x64.exe` |
| 大小 | 160.9 MB（168,670,997 字节） |
| SHA256 | `f03adc91d597481ca552551f05c60523b2c1c984359b07e336bb944b000cd7bb`（最终构建见第 6 节） |
| 签名 | **未签名**（`Get-AuthenticodeSignature` = NotSigned；无证书，构建脚本仅告警） |
| 安装方式 | NSIS，`oneClick=false`、`perMachine=false`、可选择安装目录、创建桌面/开始菜单快捷方式 |
| 卸载 | 保留用户数据（`deleteAppDataOnUninstall: false`） |

包内结构（`release/win-unpacked/resources`）：

```
backend/ScoutMindFM27.exe     本地 FastAPI 服务（含 alembic 迁移）
frontend/dist/                前端生产构建
live-reader/                  ScoutMind.LiveReader.exe / ScoutMind.Agent.exe / compatibility.json
app.asar                      Electron 主进程与预加载脚本
```

## 3. 数据保护（本次新增）

用户数据位置：`%APPDATA%\ScoutMind FM27\data\scoutmind.db`（`app.getPath('userData')/data`），
日志在 `%APPDATA%\ScoutMind FM27\logs`。

新增（`desktop-shell/main.py`）：

1. **启动时比对 Alembic 版本**：已是最新则跳过迁移，避免每次启动复制大数据库。
2. **迁移前自动备份**：复制到 `data/backups/scoutmind-<YYYYmmdd-HHMMSS>.db`，只保留最近 5 份。
3. **迁移失败保护**：记录异常与备份路径，弹出可见错误（`ScoutMind 启动失败：… 已保留原始数据库（备份：…）`），
   **不删除、不覆盖**原始数据库。
4. 备份路径跟随 `SCOUTMIND_DATABASE_URL`（桌面端与测试环境一致）。

### 验证（用仓库源码 + 打包后的 exe 各跑一次）

```
2026-11-29 11:20:06 INFO 执行数据库迁移：b8e4d1c7f2a9 → c4d5e6f7a8b9
2026-11-29 11:20:06 INFO 迁移前已备份数据库：...\backups\scoutmind-20261129-112006.db
```

- 移除更新后再次启动：`数据库已是最新版本 c4d5e6f7a8b9，跳过迁移`（不重复备份）。
- 备份文件存在且大小与源库一致 → 失败可从备份恢复。

## 4. 打包产物的运行验证（未安装）

| 验证 | 方法 | 结果 |
|---|---|---|
| 打包后端可启动 | `backend-dist\ScoutMindFM27\ScoutMindFM27.exe --headless --port 63999` | PASS，`/api/v1/health` 返回 `{"status":"ok","database":"sqlite"}` |
| 打包后端自动迁移 | 同一进程对全新临时库执行 | PASS（`空库 → c4d5e6f7a8b9`） |
| 迁移前备份 | 将临时库 downgrade 一级后启动 | PASS（生成 backups/*.db） |
| 打包 Reader 可运行 | `resources/live-reader/ScoutMind.LiveReader.exe status` | PASS，检测到 FM27 进程并判定 Verified |
| 前端资源完整 | `resources/frontend/dist/index.html` 存在 | PASS |
| 安装包结构 | `win-unpacked/resources/{backend,frontend,live-reader}` | PASS |

## 5. 全新安装 / 覆盖升级

| 项目 | 状态 | 说明 |
|---|---|---|
| Windows 10 全新安装 | `NOT_RUN` | 安装器会写入 HKCU 注册表项与桌面/开始菜单快捷方式，属于对用户系统的更改；未在未获许可时静默安装 |
| Windows 11 全新安装 | `NOT_RUN` | 同上 |
| 覆盖升级（保留数据） | `NOT_RUN` | 同上；数据目录不在安装目录内，理论上升级不会触碰 `%APPDATA%\ScoutMind FM27\data` |
| 卸载后数据保留 | `NOT_RUN` | NSIS 配置 `deleteAppDataOnUninstall: false` |

> 安装包已就绪。用户在本机双击安装即可完成上述三项；建议先备份
> `%APPDATA%\ScoutMind FM27\data\scoutmind.db`（程序本身也会在迁移前自动备份）。

## 6. 最终交付

- 安装包：`C:\Users\hukun\Desktop\安装包\ScoutMind-FM27-Setup-x64.exe`
- 校验和：`SHA256SUMS.txt`（与安装包同目录）
- 说明：`安装说明.md`
- 旧文件已在替换时删除（不保留旧版本安装包）。

最终构建的 SHA256 与字节数见 `docs/v4.2.4/V4.2.4-FINAL-REPORT.md` 的交付清单。

## 7. 已知问题

1. 安装包未签名：首次运行 SmartScreen 可能提示“未知发布者”。
2. `electron-builder` 警告 `signingHashAlgorithms` / `rfc3161TimeStampServer` 字段已弃用（不影响产物）。
3. 全新安装/覆盖升级需用户在本机执行，标记 `NOT_RUN`。
