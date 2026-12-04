# V4.5.7 架构复核（存档自动读取 → 中文姓名 → 当前俱乐部）

## 1. 现有链路（复核后确认可复用）

```
FM27 进程 (fm.exe)
   │  FMSuperScout 插件 / ScoutMind.LiveReader.exe scan
   ▼
%TEMP%\scoutmind\fmreader\<时间>\dump.json        ← meta + players + staff
   │  POST /data-hub/import 或 live_scan 后台线程
   ▼
automatic import engine
   ├─ detect_payload / validate_header
   ├─ fmscout 适配器（adapters/fmscout.py）  → 协议 PlayerRecord
   ├─ ScanImporter（ingestion/importer.py）   → players / player_instances / snapshots
   │                                           → player_availability / squad_assignments / loan_records
   └─ identity（ingestion/identity.py）        → Player.name_zh（仅游戏数据，无机器翻译）
   ▼
analytics（players / squad / transfers / recruitment / director …）
   ▼
FastAPI → 前端（PlayersView / PlayerDetail* / SquadView …）
```

## 2. 本轮确认的关键事实

- `meta` 已包含 `manager`、`managerUid`、`myClub`、`myClubUid`、`myClubRep`、`gameVersion`、`gameDate`（读取器 v1.0.0，FM27 27.1.1）。
- 球员行包含 `id / name / club / div / nat / age / ca / pa / pos / teamType / value / wage` 等；`ownerClub` 仅在“母俱乐部 ≠ 当前俱乐部”时输出（实测 558 条）。
- 俱乐部名、国籍名随游戏语言本地化：中文存档里是“埃弗顿足球俱乐部”。因此俱乐部 UID 必须使用 Unicode slug（V4.5.7 之前的 Latin-only slug 会把中文俱乐部全部压成 `fs-unknown`）。
- `squad_assignments`、`player_availability`、`loan_records` 表已存在；本轮补齐了租借方向与当前俱乐部输出。

## 3. 本轮修改的模块

| 模块 | 修改 |
|---|---|
| `backend/app/ingestion/importer.py` | 阵容归属写入 `loan_status`（permanent / loaned_in / loaned_out） |
| `backend/app/analytics/players.py` | 球员列表/详情增加当前俱乐部、注册归属、租借状态；搜索覆盖中文名/英文名/ID/俱乐部 |
| `backend/app/analytics/squad.py` | 阵容构成使用落库中文名；新增 `loans_out`（真实租借记录） |
| `frontend/src/views/PlayersView.vue` | 俱乐部列显示“租借/自由球员”与注册归属 |
| `frontend/src/components/PlayerDetailDrawer.vue`、`PlayerDetailView.vue` | 目前效力 / 注册归属 / 租借状态 |
| `frontend/src/views/SquadView.vue` | 阵容构成下方列出外租球员 |
| `backend/tests/test_v457_player_club_and_chinese_search.py` | 新增 5 个验收测试 |

## 4. 未修改

- 读取器（C#）与存档识别、经理识别、后台 save-watch 运行时沿用 V4.5.7 前一轮实现，本轮只做回归验证。
- 不修改 Branch Protection、Required Checks、既有测试。
