# V4.5.7 后台稳定性测试

- 测试日期：2026-12-04
- 环境：Windows 11 x64；Python 3.13.15；本地后端（源码运行）
- 数据库：真实数据库**副本**，已迁移至 `a7c9e1f3b5d7`（11,779 条账本）
- 活动存档：真实 FM27 存档只读绑定
- 工具：`scripts/soak-v457.ps1`（独立端口 8155，先校验端口空闲与监听进程归属）
- 原始结果：`%TEMP%\soak-v457.json`

## 一、测试方法

每分钟执行一轮：

1. `POST /api/v1/background-sync/tick`（后台同步）；
2. `GET /api/v1/background-sync/status`；
3. `GET /api/v1/currency/fm27-preferences`（含构建自动识别与状态）；
4. `GET /api/v1/intelligence/audit`（真实数据库审计）。

同时记录该后端进程的 CPU、工作集内存、线程数；任何请求失败计入错误并记录恢复。

## 二、1 小时结果（实测）

| 指标 | 结果 |
| --- | --- |
| 状态 | **PASS** |
| 实际时长 | 60.14 分钟 |
| 轮次 | 57 |
| 请求错误 | 0 |
| tick 成功 | 57 / 57 |
| status 成功 | 57 / 57 |
| 货币偏好成功 | 57 / 57 |
| 数据审计成功 | 57 / 57 |
| 峰值 CPU | 3.61%（占整机） |
| 峰值内存 | 550.1 MB |
| 最大线程数 | 6 |
| tick 平均耗时 | 2,958 ms |
| tick 最大耗时 | 115,292 ms（首次全量解析，成功完成） |
| 审计最大耗时 | 430 ms |

结论：60 分钟内无崩溃、无请求失败、无内存持续增长迹象；首次全量解析较慢但一次完成，
后续 tick 稳定。真实存档全程只读。

## 三、未执行

| 时长 | 状态 |
| --- | --- |
| 4 小时 | NOT_RUN |
| 8 小时 | NOT_RUN |

未执行项不得写成通过；建议发布后在空闲机器上补跑。

## 四、复现

```powershell
pwsh scripts/soak-v457.ps1 -Minutes 60 -Port 8155 `
  -DatabasePath "$env:TEMP\sm-sanity-v457\scoutmind.db" `
  -ActiveSave "C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-埃弗顿.fm" `
  -OutputPath "$env:TEMP\soak-v457.json"
```
