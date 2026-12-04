# 现有架构与问题（V4.5.7）

## 1. 真实调用链

```
FM27 fm.exe
  └─ ScoutMind.LiveReader.exe scan
       ├─ FMSuperScout 内核（third_party/FMSuperScout）读取内存 → dump.json
       └─ 兼容性门禁（VersionGate + compatibility-overlay.json）
  └─ backend/app/datahub/live_scan.py
       ├─ save-identity → SaveIdentity / SaveEvidence
       ├─ AutomaticDataImportEngine.run(dump.json)
       │    ├─ ingestion/adapters/fmscout.py：dump → 扫描协议
       │    └─ ingestion/importer.py：球员/俱乐部/阵容归属/经理证据落库
       └─ services/club_context.py：统一 MyClubContext
  └─ analytics/squad.py → /squad/overview、/squad/club、/squad/depth …
  └─ frontend/src/views/SquadView.vue 等页面
```

本任务没有新建第二套球员/俱乐部/存档身份模型，全部复用：

- `players`、`player_instances`、`player_snapshots`
- `clubs`、`fm_saves.user_club_id`
- `squad_assignments`
- `manager_career_spells`、`save_evidence`
- `services/club_context.py`

## 2. 本队上下文现状（修复前）

| 环节 | 现状 |
|---|---|
| 存档身份 | 已有 `SaveIdentity` + 指纹 + 会话；可用 |
| 经理识别 | 读取器有 `HumanManagers`，但姓名/俱乐部大量为空 |
| 俱乐部识别 | `meta.myClub` 为空，`fm_saves.user_club_id` 只能靠手动或载荷 `is_user_club` |
| 阵容 | `squad_assignments` 只有 CSV 导入路径；读取器不写入 |
| 前端 | 阵容页有手动选择俱乐部兜底，因此一直显示「未指定本队」 |

## 3. 关键发现（真实 dump）

对真实 dump 的统计（`20261204-060329-140`，修复前）：

- 球员 57,081；**有俱乐部名的只有 166 人（0.29%）**
- 职员 47,088；有俱乐部的只有 69 人
- 检测到 80 个俱乐部对象，只有 44 个能给出俱乐部名
- `meta.manager = "(260273002)"`、`meta.myClub = null`

进一步探测内存后确认：

- 用户经理对象存在，person UID `2002090505`，姓名 `kun hu`
- 经理合同 → 球队 → 俱乐部指针链路可读
- 俱乐部对象 `+0xC0/+0xC8` 的名称是中文：「埃弗顿足球俱乐部」「埃弗顿」
- 球队 `+0x38/+0x40` 的球员向量可读，用户球队有 23 名一线队球员

## 4. 结论

不是前端问题，也不是“没有本队”这一条数据的问题，而是**读取器与后端适配层两层都把非拉丁文字判成非法**：

1. 读取器 `PlausibleClub` 只接受拉丁字母 → 中文俱乐部/联赛名被丢弃。
2. 后端 `_club_uid` 只按 `[a-z0-9]` 生成 slug → 所有中文俱乐部压成 `fs-unknown`。

两条叠加，导致经理、俱乐部、球员归属、阵容归属一起为空。详见 `root-cause-analysis.md`。
