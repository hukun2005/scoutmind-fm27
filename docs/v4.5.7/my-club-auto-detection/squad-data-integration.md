# 全队阵容数据读取（V4.5.7）

## 1. 读取范围

读取器通过球队球员向量（`team + 0x38 / 0x40`）读取该俱乐部全部可识别球队：

- 一线队：`teamType = 0`
- 预备/其他：`teamType = 1..9`
- 青年队：`teamType >= 10`（实测 10/12）

真实埃弗顿：

| teamType | 人数 | 映射 |
|---|---|---|
| 0 | 23 | senior |
| 10 | 33 | youth |
| 12 | 11 | youth |

合计 67 人，全部带真实球员 UID、姓名、位置、CA/PA、合同、身价、工资与属性。

## 2. 协议与落库

1. `UpstreamDumpMapper`（读取器自带协议输出）：
   - 输出 `team_type` 与 `team_type_code`；
   - `coverage.teams/team_tiers = true`。
2. `fmscout.py`（后端实际导入路径）：
   - `teamType` → `row["team_type"]` / `row["team_type_code"]`；
   - 未知代码只保留原值，不归类。
3. `protocol.PlayerRecord`：新增可选 `team_type`、`team_type_code`。
4. `importer._upsert_squad_assignment`：
   - 只写 `senior/reserve/youth`；
   - 必须能解析到本存档俱乐部；
   - 唯一键 `(fm_save_id, player_instance_id, source)`，重复导入只更新；
   - `observed_at` 使用扫描时间，`raw_json` 保留原始代码。

## 3. 一线队统计口径

`analytics/squad.py`：

- 新增 `senior_assignment_ids(save_id, club_id)`：取每个球员最新归属，只返回 `senior`；
- `roster()` 有归属数据时按 `senior` 过滤；
- 没有归属数据的旧存档保持原逻辑（不把“未知”当成“没有一线队”）。

真实结果：

```
roster size = 23
squad_size  = 23
score       = 79.15
```

## 4. 球员基本信息与属性

真实 dump 已提供并成功落库：

- 唯一 ID：`save_local_uid`（玩家 UID）
- 姓名（游戏内名称，含中文名时优先 `name_zh` 规则）
- 年龄、出生日期、国籍、身高、惯用脚、位置
- CA/PA、身价、工资、合同到期
- 技术/精神/身体/门将属性（沿用既有属性映射）
- 伤病倾向、挂牌等可用性字段（有则写，无则留空）

## 5. 租借与预备队限制

当前 FM27 dump：

- 没有 `parentClub` / `ownerClub` 等租借字段（读取器警告明确）；
- 因此 `squad_assignments.loan_status` 一律保持 `unknown`，不把球员错误算作“租借在外”或“租借到队”；
- `teamType` 未出现的预备队（本次为 0 人）保持无数据，不伪造。

详见 `known-limitations.md`。

## 6. 幂等与数据安全

- 第二次导入（次日）阵容归属总数仍为 49,548，重复分组 0；
- 不修改 FM27 原始存档；
- 不重写历史快照；
- 阵容归属只更新同一 `(save, player, source)` 行。
