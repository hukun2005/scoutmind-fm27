# V4.3.3 Windows 发布准备报告

日期：2026-11-30  
状态：**发布构建 = PASS（本机）**；**真实安装/升级/卸载 = NOT_RUN**；**代码签名 = 未签名（NotSigned）**。

## 1. 桌面架构

| 组件 | 实现 | 事实 |
| --- | --- | --- |
| 桌面壳 | Electron 33 + electron-builder 25（`desktop/`） | `npm start` / `npm run dist` |
| 本地后端 | FastAPI，PyInstaller 打包（`.build-venv`） | `scripts/build-installer.ps1` |
| 读取器 | `ScoutMind.LiveReader.exe` 自包含单文件 | `scripts/publish-windows.ps1` |
| 桌面代理 | `ScoutMind.Agent.exe` 自包含单文件 | 与 Reader 同目录 |
| 安装包 | NSIS（`ScoutMind-FM27-Setup-x64.exe`） | `desktop/electron-builder.yml` |
| 数据 | 本地 SQLite，不依赖云端 | `SCOUTMIND_DATABASE_URL` |

## 2. 本轮执行结果

### 2.1 发布可执行文件

`pwsh -File scripts/publish-windows.ps1` → **PASS**

- `publish/win-x64/ScoutMind.LiveReader.exe`（37,978,916 bytes）
- `publish/win-x64/ScoutMind.Agent.exe`
- `compatibility.json`、`scanner.sample.json`

### 2.2 读取器真实状态（本机 FM27 正在运行）

`ScoutMind.LiveReader.exe status`：

```
状态        : Compatible
FM27 进程   : pid 104128 (fm.exe)
游戏        : appId=4530370 build=26620374 版本=27.1.0
插件        : 27.1.0+2505117
兼容性      : Verified
```

说明发布产物能在真实环境识别游戏、定位插件并通过版本闸门。

### 2.3 安装包

`pwsh -File scripts/build-installer.ps1 -SkipFrontend` → **PASS**

- 产物：`release/ScoutMind-FM27-Setup-x64.exe`（172.4 MB）
- SHA256：`c6dddd1003e2941ac841eeeed4768325046cb3a8249290384f1ae76cd10f3984`
- 签名：**NotSigned**（未配置 PFX；脚本明确输出“安装包未签名”）
- electron-builder 提示两个字段已弃用（`signingHashAlgorithms`、`rfc3161TimeStampServer`），后续应迁移到 `win.signtoolOptions`（非阻塞）。

## 3. 安装路径与数据路径（代码审计）

| 项目 | 行为 | 证据 |
| --- | --- | --- |
| 安装目录 | NSIS `allowToChangeInstallationDirectory: true`，非 perMachine | `electron-builder.yml` |
| 用户数据 | 卸载不删除应用数据（`deleteAppDataOnUninstall: false`） | 同上 |
| 首次启动 | Electron 主进程拉起 PyInstaller 后端并等待健康检查 | `desktop/main` |
| 数据库初始化 | Alembic 迁移在启动时执行（后端） | `backend/app/database.py` |
| 日志 | 本地文件；高级诊断页可导出 | 既有实现 |

## 4. 未验证项（不得声称通过）

| 项目 | 状态 | 原因 |
| --- | --- | --- |
| 在干净 Windows 10/11 上安装 | **NOT_RUN** | 未在干净虚拟机执行 |
| 升级安装（旧版覆盖新版） | **NOT_RUN** | 同上 |
| 卸载并保留用户数据 | **NOT_RUN** | 同上 |
| 首次启动端到端（安装→连接 FM27→导入→分析） | **NOT_RUN** | 同上 |
| 代码签名与 SmartScreen | **未签名** | 无证书 |

## 5. 用户体验要求核对

- 普通用户步骤（安装 → 启动 → 连接 FM27 → 导入 → 查看）由 Electron 主界面引导；Reader/Agent 参数不暴露在普通流程。
- 高级诊断（Reader 路径、版本闸门、日志）保留在设置/诊断区域。
- 本轮未新增菜单或技术标签。

## 6. 结论

发布链路在本机可重复构建并产出未签名安装包；真实安装/升级/卸载必须在干净 Windows 环境验证后才能声称“可发布给普通用户”。当前建议：**可进入真实游戏测试；安装包仅限内部测试，不对外发布。**
