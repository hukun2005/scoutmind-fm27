# 真实样本验收证据（V4.5.7 本队自动识别）

执行日期：2026-12-04
执行方式：在**真实数据库副本**上导入**真实 FM27 内存 dump**，不修改用户正在使用的数据库。

## 环境

| 项目 | 值 |
|---|---|
| 游戏 | Football Manager 27（简体中文界面） |
| 进程 | `fm.exe` pid 17816 |
| 构建号 | `26797085`（Steam `appmanifest_4530370.acf`） |
| 插件版本 | `27.1.1+2511875` |
| dump | `%TEMP%\scoutmind\fmreader\20261204-063336-246\dump.json` |
| 存档 | 我的 FM27 存档 |
| 读取器 | 仓库 Release 构建（`ScoutMind.LiveReader.exe`） |
| 数据库 | `%APPDATA%\ScoutMind FM27\data\scoutmind.db` 的 SQLite 在线备份副本 |

## dump 元数据（真实）

```json
{
  "generated": "2026-12-04T14:33:43",
  "gameDate": "2027-08-21",
  "gameDateSource": "memory",
  "pluginVersion": "1.0.0",
  "game": "FM27",
  "gameVersion": "27.1.1",
  "supportedVersion": "27.1",
  "versionOk": true,
  "manager": "kun hu",
  "managerUid": 2002090505,
  "myClub": "埃弗顿足球俱乐部",
  "myClubUid": 650,
  "myClubRep": 7364,
  "currency": "GBP"
}
```

## 第一次导入结果（真实 dump → 数据库副本）

| 指标 | 结果 |
|---|---|
| 引擎状态 | `PASS` |
| 检测来源 | `fmscout_dump` |
| 球员 | 57,066 |
| 俱乐部 | 4,358 |
| 阵容归属（SquadAssignment） | 49,548 |
| 本队自动写入 | `user_club_id=1355`，`user_club_source=payload_clubs` |
| 本队名称 | 埃弗顿足球俱乐部（英格兰超级联赛） |
| 本队球员 | 67（一线队 23、青年队 44、预备队 0） |
| 经理任期 | `kun hu` / `known` / `埃弗顿足球俱乐部` / `is_current=1` |

## 第二次导入（次日 `meta.generated`，验证幂等）

| 指标 | 结果 |
|---|---|
| 引擎状态 | `PASS` |
| 阵容归属总数 | 49,548（与第一次相同） |
| 重复阵容归属分组 | 0 |
| 经理任期总数 | 1（没有重复区间） |

## 阵容 API 结果（同一个副本数据库）

```
user_club = 埃弗顿足球俱乐部
roster size = 23
squad_size = 23
score = 79.15
前 5 名：Jordan Pickford (155), Ronald Araujo (154), Jarrad Branthwaite (153), Marc Casadó (149), Rayan (145)
```

## MyClubContext 结果（同一个副本数据库）

```json
{
  "manager_identification_status": "MANAGER_IDENTIFIED",
  "club_identification_status": "CLUB_IDENTIFIED",
  "squad_sync_status": "SQUAD_READY",
  "squad_last_synced_at": "2026-12-05T14:33:43",
  "squad": {"total": 67, "counts": {"senior": 23, "youth": 44}},
  "club": "埃弗顿足球俱乐部",
  "manager": "kun hu"
}
```

## 兼容性验证（读取器变更后重新执行）

`validate-build --build 26797085 --json` → `verdict=compatible`、`overlayWritten=true`，
96 名球员 / 71 个俱乐部 / 50 个偏移一致。原始输出见 `validate-build-26797085.json`。
