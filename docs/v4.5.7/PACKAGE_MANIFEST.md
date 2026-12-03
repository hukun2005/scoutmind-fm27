# V4.5.7 Windows 安装包清单

- 产物：`release/ScoutMind-FM27-Setup-x64.exe`
- 大小：189,460,247 字节（180.7 MB）
- SHA-256：`2e3079d73655231ba467e3edbc4c484d79e345d0054bd7e5ac1acf942760014f`
- 构建时间：2026-12-03
- 构建命令：

```powershell
pwsh -NoProfile -File scripts/publish-windows.ps1
pwsh -NoProfile -File scripts/build-installer.ps1 -SkipFrontend
```

说明：`-SkipFrontend` 复用了本轮已通过的 `vue-tsc` + `vite build` 产物；
未跳过后端 PyInstaller、未跳过 Reader 发布、未跳过 NSIS。

## 一、安装包内主要组件

| 组件 | 路径 | 说明 |
| --- | --- | --- |
| Electron 主程序 | `ScoutMind FM27.exe` | 产品版本 4.5.7.0 |
| 前端 | `resources/frontend/` | 生产构建（index.html + assets） |
| 本地服务 | `resources/backend/ScoutMindFM27.exe` | PyInstaller，无需 Python |
| 真实数据读取器 | `resources/live-reader/ScoutMind.LiveReader.exe` | 自包含单文件 |
| 桌面代理 | `resources/live-reader/ScoutMind.Agent.exe` | 自包含单文件 |
| 兼容清单 | `resources/live-reader/compatibility.json` | 构建闸门 |
| 扫描器示例 | `resources/live-reader/scanner.sample.json` | 配置样例 |
| 卸载器 | NSIS uninstaller | 默认保留用户数据 |

## 二、包内容检查

| 检查 | 结果 |
| --- | --- |
| 解包文件数 | 573 |
| 解包大小 | 410.5 MB |
| 包含 `test_*.py` | 0 |
| 包含 pytest 相关文件 | 0 |
| 包含 `.db` 数据库 | 0 |
| 包含 `ScoutMind.LiveReader.exe` | 是 |
| 包含 `ScoutMind.Agent.exe` | 是 |
| 包含前端 `index.html` | 是 |
| 产品版本 | 4.5.7.0 |

## 三、不包含的内容

- 后端测试、前端测试、Playwright 测试与截图；
- 开发依赖、`.venv`、`.build-venv`、源码缓存；
- 用户数据库、真实存档、日志、临时文件；
- 任何代码签名证书或私钥。

## 四、安装行为

- 安装类型：NSIS assisted（非一键静默）；
- 默认按用户安装，不强制管理员；
- 卸载保留 `%APPDATA%\ScoutMind` 数据（`deleteAppDataOnUninstall=false`）；
- 未提供证书，安装包未签名（`NotSigned`）。

## 五、校验命令

```powershell
Get-FileHash release\ScoutMind-FM27-Setup-x64.exe -Algorithm SHA256
Get-AuthenticodeSignature release\ScoutMind-FM27-Setup-x64.exe
```

## 六、产物位置

- 安装包：`release/ScoutMind-FM27-Setup-x64.exe`
- 校验文件：`release/SHA256SUMS.txt`
- 解包目录：`release/win-unpacked/`

这些构建产物不提交到 Git 仓库。
