# V4.3.5 Phase 5 — Windows 安装 / 升级 / 卸载验收

## 1. 构建产物（REAL）

| 项目 | 值 |
| --- | --- |
| 安装包 | `release/ScoutMind-FM27-Setup-x64.exe` |
| 版本（文件属性） | `FileVersion=4.3.5`、`ProductVersion=4.3.5` |
| 大小 | 173.2 MB |
| SHA256 | `c6abaed9df48b76f3a456ef8b42c89ba163ae5fd7a01d3c519183a8134708db6` |
| 签名 | **NotSigned**（无代码签名证书） |
| 打包内容 | `resources/backend/ScoutMindFM27.exe`（19.5 MB）、`resources/frontend`、`resources/live-reader`（LiveReader 36.2 MB / Agent 36.3 MB） |
| 构建命令 | `scripts/build-installer.ps1 -Version 4.3.5 -SkipFrontend` |
| 构建结果 | 完成，`SHA256SUMS.txt` 与安装包一致 |

NSIS 配置（`desktop/electron-builder.yml`）：非 oneClick、perMachine=false、允许改安装目录、创建桌面/开始菜单快捷方式、卸载保留 AppData、安装后运行。

## 2. 逐项验收

| 验收项 | 状态 | 说明 |
| --- | --- | --- |
| 安装包可构建 | PASS | 上述产物 |
| 版本元数据正确 | PASS | 4.3.5 |
| 打包内含后端/前端/Reader | PASS | 目录与体积已核对 |
| 代码签名 | FAIL（无证书） | SmartScreen 会提示未知发布者 |
| 全新机器安装 | NOT_RUN | 无干净 Windows 环境/虚拟机 |
| 从 4.3.4 升级覆盖 | NOT_RUN | 未在干净环境执行；当前机器为开发环境 |
| 卸载清理 | NOT_RUN | 同上 |
| 卸载保留用户数据 | 配置为 `deleteAppDataOnUninstall=false` | 设计确认，未实测 |
| 安装后启动并读取真实存档 | BLOCKED | 游戏当前未载入存档（probe < 20） |

## 3. 已知环境问题（与安装相关）

1. **开发库 schema 陈旧**：`backend/data/scoutmind.db` 缺少 `background_tasks` 表，用默认配置直接启动会报
   `no such table: background_tasks`。安装包内后端使用打包/迁移后的库，不受此影响；开发复现需先
   `alembic upgrade head`。
2. **旧应用库缺列**：`%APPDATA%\ScoutMind FM27\data\scoutmind.db`（2026-11-29）启动日志出现
   `no such column: agent_tasks.club_id`，Agent Runtime 恢复被跳过（非致命）。升级时应执行迁移。
3. 打包使用 `.build-venv` 的 PyInstaller；本轮已重新构建后端以包含 V4.3.5 的导入修复。

## 4. 结论

- V4.3.5 安装包可构建、版本正确、内容齐全；**未签名**。
- 真正的“干净安装 → 启动 → 升级 → 卸载”需要在隔离环境执行，本轮 **NOT_RUN**，不冒充通过。
- 安装包 SHA256 已记录，可用于后续校验。
