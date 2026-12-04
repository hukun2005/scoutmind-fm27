# 「未指定本队」根因分析（V4.5.7）

## 1. 结论

根因是**两层非拉丁字符过滤**，不是前端、也不是单一字段缺失：

| 层 | 位置 | 行为 | 后果 |
|---|---|---|---|
| 读取器 | `third_party/FMSuperScout/src/Dumper.cs` → `PlausibleClub` | 只接受 `A-Z/a-z` 至少 2 个，中文名 `weird++` | 中文俱乐部名/联赛名全部判非法 |
| 后端 | `backend/app/ingestion/adapters/fmscout.py` → `_club_uid` | `[^a-z0-9]+ → "-"`，中文 slug 为空 | 所有中文俱乐部压成同一个 `fs-unknown` |

叠加后的真实数据表现：

- `ResolveClub`（person → contract → team → club）读到了俱乐部指针，但 `ClubNameOf` 返回 `null`；
- 球员 `club` 字段为空 → `player_instances.club_id` 为空；
- `meta.myClub` 为空 → 载荷没有 `is_user_club`；
- `fm_saves.user_club_id` 为空 → `analytics/squad.py:user_club()` 返回 `None`；
- `SquadView.vue` 收到 404 `user_club_missing` → 显示「未指定本队」和手动选择框。

## 2. 证据链

### 2.1 修复前真实 dump 统计

```
players 57081，有俱乐部 166（0.29%）
staff 47088，有俱乐部 69
meta.manager = "(260273002)"
meta.myClub = null
```

### 2.2 内存探测（SCOUTMIND_MANAGER_DIAG=1）

```
DIAG mgr obj=0x... person=... uid=2002090505 name=kun hu club=-
DIAG   TEAM 0x20325A58E40 tt=0 club30=0x2032084C810 name=-
DIAG     club30+0xC0 ind=「埃弗顿足球俱乐部」 plausible=False
DIAG     club30+0xC8 ind=「埃弗顿」         plausible=False
DIAG   team+0x38 vec cnt=23 direct=23
```

即：**经理、球队、俱乐部指针、23 人一线队全部可读，唯一被拒绝的是“中文字符不算俱乐部名”**。

### 2.3 后端 slug

修复前：

```
_club_uid("埃弗顿足球俱乐部") = "fs-unknown"
_club_uid("维尼亚德尔马埃弗顿") = "fs-unknown"
```

导致 4,000+ 个俱乐部共用一个 UID；`meta.myClub` 永远匹配不到。

### 2.4 第三个问题：一线队人数

即使本队识别成功，`analytics/squad.py:roster()` 按 `player_instances.club_id` 取全部球员，
会把一线队 + 青年队混在一起。真实埃弗顿 67 人（23 一线队 + 44 青年队），
修复前会显示 67 人，而不是 23 人。

## 3. 根因分类

| 分类 | 是否存在 | 说明 |
|---|---|---|
| BUILD_NOT_REGISTERED | 否 | Build 26797085 已登记且验证通过 |
| BUILD_PARSE_ERROR | 否 | Steam 构建号读取正常 |
| COMPATIBILITY_LOOKUP_ERROR | 否 | `/data-hub/status` 返回 COMPATIBLE |
| REGISTRY_SYNC_ERROR | 否 | 覆盖清单与登记表一致 |
| READER_VERSION_MISMATCH | 否 | 插件 27.1.1+2511875 匹配 |
| COMPATIBILITY_UNVERIFIED | 否 | 本次重新执行 validate-build 仍为 compatible |
| SAVE_IDENTITY_UNCONFIRMED | 否 | 存档指纹可确认 |
| **DATABASE_STATE_ERROR** | 是（部分） | `fm_saves.user_club_id` 从未被自动赋值 |
| **CACHE_STALE** | 否 | 不涉及缓存 |
| **其他（本次新增）** | 是 | 读取器/适配层非拉丁字符过滤 + 一线队统计口径 |

## 4. 修复点

1. `PlausibleClub`：改为“至少 2 个 Unicode 字母、无控制/替换字符、仅允许常见名称标点”。
2. `_club_uid`：NFKC 规范化 + Unicode `\w` slug + 哈希兜底。
3. `teamType`：读取器与适配层统一映射 `0=senior / 1-9=reserve / >=10=youth`，原始代码保留。
4. `importer`：按 `team_type` 自动写 `squad_assignments`（只写能解析到俱乐部的球员）。
5. `analytics/squad.py:roster`：有阵容归属时只统计 `senior`；没有归属时回退旧行为。
6. `club_context.build`：增加经理/俱乐部/阵容/兼容性状态字段。
7. `live_scan`：把读取器检测到的真实构建号写回 `fm_saves.game_build`。
