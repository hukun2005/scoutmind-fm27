# 真实 FM27 验收结果（V4.5.7）

## 状态：PASS WITH LIMITATIONS

真实 FM27 上已跑通「存档 → 经理 → 教练俱乐部 → 阵容 → MyClubContext → 阵容分析」，
但多存档切换、关闭/重启游戏、租借归属与部分页面点击验收未执行或受数据源限制。

## 1. 环境

| 项目 | 值 |
|---|---|
| 游戏 | FM27，简体中文界面，pid 17816 |
| 构建号 | `26797085` |
| 插件 | `27.1.1+2511875` |
| 读取器 | 仓库 Release 构建 |
| 存档 | 我的 FM27 存档 |
| 数据库 | 真实库的 SQLite 副本（避免影响正在运行的应用） |

## 2. 执行结果

| 步骤 | 结果 | 证据 |
|---|---|---|
| 识别游戏构建号 | PASS：26797085 | Steam appmanifest / `status --json` |
| 兼容性验证 | PASS：compatible，overlay 已写 | `evidence/validate-build-26797085.json` |
| 读取真实 dump | PASS | `evidence/dump-meta-latest.json` |
| 自动识别经理 | PASS：`kun hu`，UID 2002090505 | dump meta |
| 自动识别本队 | PASS：`埃弗顿足球俱乐部`，UID 650 | dump meta + 数据库 |
| 自动写入 user_club | PASS：`payload_clubs` | 数据库副本 |
| 读取一线队 | PASS：23 人 | `squad_assignments` |
| 读取青年队 | PASS：44 人（teamType 10/12） | `squad_assignments` |
| 读取预备队 | 0 人（该存档无该梯队数据） | `squad_assignments` |
| 球队总人数 | 67 人 | `player_instances.club_id=1355` |
| 阵容人数口径 | PASS：一线队 23，不是 67 | `analytics.squad.roster` |
| 阵容评分 | PASS：79.15 | `/squad/overview` 等价调用 |
| 经理任期 | PASS：kun hu / 埃弗顿 / current | `manager_career_spells` |
| 二次导入幂等 | PASS：归属 49,548 不变、重复 0 | 验收脚本 |
| 转会记录 | 数据源不提供（0 条），未宣称兼容 | dump 警告 |
| 游戏日期 | 读取到 2027-08-21，但来源未做独立核验 | dump meta |
| 关闭/重启游戏 | NOT_RUN | 验收期间游戏保持运行 |
| 真实切换存档 | NOT_RUN | 本机只有 1 个真实存档 |
| 前端页面点击 | NOT_RUN | 接口链路与构建已通过 |

## 3. 关键真实数值

```
players            = 57,066
clubs              = 4,358
squad_assignments  = 49,548
本队球员           = 67（senior 23 / youth 44 / reserve 0）
roster (一线队)    = 23
score              = 79.15
manager            = kun hu
club               = 埃弗顿足球俱乐部（英格兰超级联赛）
```

## 4. 结论

核心数据链路已在真实 FM27 上验证通过；未执行项已明确标记为 `NOT_RUN`，
不把它们计入 PASS。完整限制见 `known-limitations.md`。
