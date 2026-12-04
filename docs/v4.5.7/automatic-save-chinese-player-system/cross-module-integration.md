# 跨模块统一数据接入

## 1. 统一数据服务

| 能力 | 单一实现位置 |
|---|---|
| 本队上下文 | `services/club_context.py` |
| 球员列表/详情/搜索 | `analytics/players.py` |
| 当前俱乐部/租借字段 | `analytics/players.py::_club_relation_fields` |
| 阵容与构成 | `analytics/squad.py` |
| 中文名 | `localization/player_name_zh.py` + `Player.name_zh` |

其他模块只调用这些服务，不重复实现球员身份或姓名逻辑。

## 2. 模块对应关系

| 模块 | 使用内容 |
|---|---|
| 阵容分析 | `club_context` 本队 + `squad_overview`（当前俱乐部、中文名、租借） |
| 球探中心 | `/players` 全球球员（含当前俱乐部、中文名） |
| 球员搜索 | `/players?query=` 支持中文名/英文名/ID/俱乐部名/俱乐部 ID |
| 球员详情 | `/players/{id}` 的 `summary`（当前效力、注册归属、租借状态） |
| 球员对比 | 复用 `/players` 行结构，球员身份为 `instance_id` |
| 转会雷达 / 推荐 | 使用 `club_id` 排除本队；当前俱乐部字段用于候选判断 |
| AI 转会总监 | 本队阵容来自 `squad_overview`，全球球员来自 `/players` |
| 历史转会 | 保留交易发生时的俱乐部快照，不被当前俱乐部覆盖 |
| 球员收藏 | 以 `instance_id` 关联，中文名更新不影响 |
| 数据导出 | 输出 `name_zh`（存在时）与 `current_club` |

## 3. 搜索行为

同一球员：

```
query=皮克福德   → Jordan Pickford
query=Pickford   → Jordan Pickford
query=28054565   → Jordan Pickford
query=埃弗顿足球俱乐部 → 本队全部球员
query=784        → 本队全部球员（俱乐部 ID）
```

实现：`analytics/players.py` 的 `or_(full_name LIKE, name_zh LIKE, club_id IN (俱乐部名匹配), 数字匹配 UID/Player/Club/Instance)`。

## 4. 回归保护

`backend/tests/test_v457_player_club_and_chinese_search.py` 验证列表、详情、搜索、阵容四处输出一致。
