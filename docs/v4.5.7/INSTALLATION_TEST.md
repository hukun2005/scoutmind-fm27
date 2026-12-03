# V4.5.7 安装与升级测试

- 安装包：`release/ScoutMind-FM27-Setup-x64.exe`（180.7 MB / 189,470,062 字节）
- SHA-256：`6287e3b6dedad54c448fcb0b1a99ccce72258615a378cec37e0a7b32d7d62068`
- 签名状态：`NotSigned`（未提供 PFX 证书）
- 测试日期：2026-12-04
- 测试环境：Windows 11 x64（10.0.26300），本机隔离目录 + 独立 `--user-data-dir`
- 自动化脚本：`scripts/acceptance-install-v457.ps1`

## 一、实际安装验收结果

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 静默全新安装 | PASS | 退出码 0；安装目录生成 |
| 安装文件完整 | PASS | 主程序、后端、前端、Reader 4 项关键文件齐全 |
| 首次冷启动 | PASS | 后端健康检查 `status=ok`，动态端口 64437 |
| 数据库初始化 | PASS | `data/scoutmind.db` 生成（2,273,280 字节） |
| 第二次启动 | PASS | 退出后重新启动，后端就绪（端口 53193） |
| 用户数据隔离 | PASS | 使用 `--user-data-dir` 指向独立测试目录，未触碰真实用户数据 |
| 覆盖安装（同版本） | PARTIALLY_VERIFIED | 覆盖后程序与用户数据库均保留；未做 V4.5.6→V4.5.7 安装器实测 |
| 卸载 | PASS | 程序目录移除，用户数据库保留 |
| 卸载保留用户数据 | PASS | 符合 `deleteAppDataOnUninstall=false` |
| 已签名 | FAIL（设计内） | 未提供证书，安装包未签名，SmartScreen 会提示未知发布者 |

`acceptance-result.json` 记录完整步骤与状态。

## 二、覆盖升级（V4.5.6 → V4.5.7）

- 本机没有可用的 V4.5.6 安装器副本，因此**未执行**安装器级 V4.5.6→V4.5.7 覆盖升级；
  该步骤标记 **NOT_RUN**，不得写成通过。
- 已完成的替代验证：
  1. 同版本覆盖安装：程序与用户数据保留（PARTIALLY_VERIFIED）；
  2. 真实数据库**副本**从 `d4e5f6a7b8c9` 升级到 `a7c9e1f3b5d7`，
     11,779 条账本无丢失（见 `DATABASE_MIGRATION.md`）；
  3. 升级后端到端接口验证：货币状态 `FM27_DETECTED`，模式切换正常。

## 三、冷启动覆盖矩阵

| 场景 | 状态 |
| --- | --- |
| 首次启动 | PASS（实测） |
| 第二次启动 | PASS（实测） |
| 数据库已存在时启动 | PASS（实测，第二次启动复用数据库） |
| Windows 重启后启动 | NOT_RUN（未重启系统） |
| 后端异常后启动 | NOT_RUN（未注入异常） |
| FM27 未运行时启动 | PASS（安装验收期间游戏未由脚本启动） |
| FM27 运行时启动 | PARTIALLY_VERIFIED（开发环境真实存档只读运行） |

## 四、验证命令

```powershell
# 校验安装包
Get-FileHash release\ScoutMind-FM27-Setup-x64.exe -Algorithm SHA256
Get-AuthenticodeSignature release\ScoutMind-FM27-Setup-x64.exe

# 复现隔离安装验收（不触碰真实用户数据）
pwsh scripts/acceptance-install-v457.ps1
```

## 五、结论

- 构建、包内容、全新安装、冷启动、数据库初始化、卸载：**PASS（本机实测）**。
- V4.5.6→V4.5.7 安装器覆盖升级：**NOT_RUN**（缺旧安装器），已有数据库副本升级证据。
- Windows 重启后/异常注入启动：**NOT_RUN**，已在发布检查清单保留。
- 安装包未签名：**ACCEPTED_RISK**，正式分发前建议提供 PFX 证书。
