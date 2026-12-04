# V4.5.7 最终验收

- 版本：4.5.7（RC）
- 分支：`feature/v4.5.7-release-hardening`
- PR：#61（Draft，不合并 main）
- 日期：2026-12-04
- 安装包：`release/ScoutMind-FM27-Setup-x64.exe`
  - 180.7 MB（189,470,062 字节）
  - SHA-256：`6287e3b6dedad54c448fcb0b1a99ccce72258615a378cec37e0a7b32d7d62068`
  - 未签名（NotSigned）

## 一、验收结论

**GO（建议进入合并评审）**，前提是 PR #61 最新 CI 7/7 通过；本次提交后以最新 run 为准。

- 不合并 PR、不创建正式 Release、不直推 main；
- 下列 NOT_RUN 项已在发布说明与检查清单中标注，未写成通过。

## 二、本轮完成的关键修复

### P0：存档路径安全

- `/intelligence/ledger-coverage` 与 `/transfer-ledger/sync` 移除客户端 `save_path`；
- 只读取当前绑定存档，新增 `save_path_guard.py`：绝对路径、拒绝 `..`、
  符号链接/目录联接越界、目录外、非 `.fm`、不可读、存档身份不匹配；
- 错误不回显服务器路径；
- 11 项安全测试 PASS；真实存档覆盖率结果与修复前一致
  （`declared=21,608`、`read=11,779`、`ratio=0.5451`）。

### P1：货币双模式

- `mode=follow_fm27`（默认）/ `independent`；
- 默认模式覆盖旧 `source=user`，游戏内货币变化全局同步；
- 独立模式需用户明确选择，自动同步不覆盖；
- 设置页构建号由后端从活动存档自动读取；
- 统一状态：`FM27_DETECTED` / `USER_DISPLAY_OVERRIDE` / `UNRESOLVED` /
  `BUILD_MISMATCH` / `PREFERENCE_UNAVAILABLE`；
- 18 项货币测试 PASS；真实数据库副本端到端验证 GBP↔独立 EUR↔跟随 GBP。

### 数据库

- 新增迁移 `a7c9e1f3b5d7`，已有用户默认 `follow_fm27`，不改写显示币种；
- 真实数据库副本升级：11,779 条账本无丢失。

## 三、验证证据

| 项目 | 结果 |
| --- | --- |
| 本地全量后端测试 | 1,298 passed / 4 skipped / 0 failed（exit 0） |
| 新增路径安全测试 | 11 PASS |
| 新增货币模式测试 | 18 PASS |
| 前端类型检查 + 构建 | PASS |
| 依赖安全 | Python 0 / .NET 0 / npm 1 MEDIUM（ACCEPTED_RISK） |
| Windows 安装/冷启动/卸载 | PASS（本机隔离 user-data） |
| 同版本覆盖安装 | PARTIALLY_VERIFIED |
| V4.5.6→V4.5.7 安装器升级 | NOT_RUN（缺旧安装器） |
| 1 小时稳定性 | PASS（57 轮，0 错误，峰值内存 550 MB） |
| 4/8 小时稳定性 | NOT_RUN |
| CI 7 Job | 以 PR #61 最新 run 为准 |

## 四、未执行 / 风险

| 项 | 状态 | 说明 |
| --- | --- | --- |
| 4 小时 / 8 小时稳定性 | NOT_RUN | 建议发布后补跑 |
| V4.5.6→V4.5.7 安装器升级 | NOT_RUN | 缺旧安装器；数据库副本升级已验证 |
| Windows 重启后/异常注入启动 | NOT_RUN | 未重启系统 |
| 安装包代码签名 | ACCEPTED_RISK | 未提供 PFX 证书 |
| npm echarts 5.x XSS | ACCEPTED_RISK | 仅渲染本地数值；计划发布后升级 6.x |
| 租借月费/附加奖励语义 | PARTIALLY_VERIFIED | 未在游戏界面逐笔复核 |

## 五、合并前必须满足

1. PR #61 最新 CI 7/7 通过（Backend、Upload/isolation、Frontend、
   PostgreSQL、.NET、Playwright、Quality Gate）；
2. 人工复核本文件与 `KNOWN_LIMITATIONS.md`；
3. 不合并 main、不创建正式 Release，除非产品负责人明确要求。
