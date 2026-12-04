# Build 26797085 兼容性验证

## 1. 环境

| 项目 | 值 |
|---|---|
| 游戏 | Football Manager 27 |
| 构建号 | 26797085 |
| 插件/读取器 | 27.1.1 / ScoutMind.LiveReader（net10.0） |
| 游戏语言 | 简体中文 |
| 日期 | 2026-12-04 |

## 2. 验证矩阵

| 能力 | 结果 | 证据 |
|---|---|---|
| 游戏进程识别 | PASS | fm.exe 运行中被 live_scan 探测 |
| 存档识别 | PASS | dump 生成于 `%TEMP%\scoutmind\fmreader\20261204-071303-873` |
| 经理身份字段 | PASS | `meta.manager = kun hu`，`managerUid = 2002090505` |
| 任职/本队字段 | PASS | `myClub = 埃弗顿足球俱乐部`，`myClubUid = 650` |
| 俱乐部 ID | PASS | 4,358 俱乐部，中文名可读 |
| 球员 ID | PASS | 57,081 条，UID 稳定 |
| 球员姓名字段 | PASS（英文） | dump `name` 为英文原名 |
| 简体中文姓名资源 | PARTIAL | 22,063 / 57,081（38.66%），详见姓名研究 |
| 当前俱乐部字段 | PASS | `club` 全量；导入后 52,003 个实例关联俱乐部 |
| 租借关系 | PASS（部分） | `ownerClub` 558 条 → loan_records 558 |
| 球队阵容读取 | PASS | 49,548 条，含 senior/reserve/youth |

## 3. 未验证项（NOT_RUN / BLOCKED）

- 游戏退出后重新启动的真实扫描（本轮未操作游戏生命周期）。
- 两个真实存档之间切换的端到端验证（自动化测试覆盖，真实操作 NOT_RUN）。
- 租借开始/结束日期的精确性（读取器未提供，BLOCKED）。

## 4. 结论

build 26797085 **只读读取链路可用**，可以导入阵容、当前俱乐部与租借归属；
中文姓名覆盖受游戏本地化资源限制，按既定回退策略保留英文。
不得将 PARTIAL/NOT_RUN 表述为完全兼容。
