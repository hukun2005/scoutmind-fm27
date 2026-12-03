# V4.5.7 安装与升级测试

- 安装包：`release/ScoutMind-FM27-Setup-x64.exe`（180.7 MB）
- SHA-256：`2e3079d73655231ba467e3edbc4c484d79e345d0054bd7e5ac1acf942760014f`
- 签名状态：`NotSigned`（未提供 PFX 证书）
- 测试日期：2026-12-03

## 一、已完成

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 安装包构建 | PASS | NSIS 成功生成 exe |
| 哈希生成 | PASS | `release/SHA256SUMS.txt` |
| 包内容完整性 | PASS | 573 文件 / 410.5 MB 解包 |
| 后端服务已打包 | PASS | `resources/backend/ScoutMindFM27.exe` |
| Reader 二进制 | PASS | `ScoutMind.LiveReader.exe` + `Agent.exe` |
| 前端产物 | PASS | `resources/frontend/index.html` |
| 测试/数据库未混入 | PASS | 0 个 `test_*.py`、0 个 `.db` |
| 产品版本 | PASS | FileVersion 4.5.7，ProductVersion 4.5.7.0 |
| 卸载保留用户数据 | PASS（配置审查） | `deleteAppDataOnUninstall=false` |

## 二、未执行（明确说明）

| 测试 | 状态 | 原因 |
| --- | --- | --- |
| 在当前机器运行安装向导并完成安装 | NOT_RUN | 会写入系统安装目录/开始菜单，且当前正在使用同一应用与游戏 |
| 安装后冷启动完整验收 | NOT_RUN | 同上；避免与正在运行的后台服务（127.0.0.1:8000）冲突 |
| 卸载测试 | NOT_RUN | 未执行安装，故未卸载 |
| 全新 Windows 虚拟机 | NOT_RUN | 当前环境没有可用虚拟机 |
| 覆盖升级实测 | PARTIALLY_VERIFIED | 已用真实数据库**副本**完成升级迁移验证（11,779 条无丢失），但未走安装器覆盖路径 |

未执行的步骤不得记为通过。

## 三、可复现的安装/升级测试步骤

```powershell
# 1. 校验安装包
Get-FileHash release\ScoutMind-FM27-Setup-x64.exe -Algorithm SHA256
Get-AuthenticodeSignature release\ScoutMind-FM27-Setup-x64.exe

# 2. 备份用户数据（推荐）
Copy-Item "$env:APPDATA\ScoutMind" "$env:USERPROFILE\ScoutMind-backup" -Recurse -Force

# 3. 交互安装（记录版本与路径）
Start-Process release\ScoutMind-FM27-Setup-x64.exe -Wait

# 4. 冷启动检查
Start-Process "$env:LOCALAPPDATA\Programs\ScoutMind FM27\ScoutMind FM27.exe"
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health

# 5. 覆盖升级：再次运行新安装包，确认数据库与设置保留
# 6. 卸载：设置 → 应用 → ScoutMind FM27 → 卸载，确认 %APPDATA%\ScoutMind 仍在
```

## 四、安装前建议

1. 关闭正在运行的 ScoutMind 与游戏；
2. 备份 `%APPDATA%\ScoutMind`；
3. 确认端口 8000 未被其他实例占用；
4. 安装包未签名时，Windows SmartScreen 会提示“未知发布者”，需用户确认。

## 五、结论

- 构建与包内容：PASS。
- 真实安装/卸载/覆盖升级：NOT_RUN，已在发布检查清单中保留。
- 升级数据安全：真实数据库副本迁移 PASS（见 `DATABASE_MIGRATION.md`）。
