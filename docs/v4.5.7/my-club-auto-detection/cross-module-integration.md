# 全应用接入情况（V4.5.7）

## 1. 统一来源

本队身份的单一事实来源仍是 `fm_saves.user_club_id`；
统一上下文是 `services/club_context.build()`；统一阵容统计是 `analytics/squad.py`。

阵容页、球探、转会、AI 总监等模块原本已经通过上述服务读取，**不需要各自再实现一套识别逻辑**。
本次修复的是这些服务共同依赖的数据：俱乐部、球员归属、阵容归属和经理任期。

## 2. 接入清单

| 功能 | 读取位置 | 现状 |
|---|---|---|
| 阵容分析 | `/squad/club`、`/squad/overview` → `user_club()` / `roster()` | 自动显示本队；一线队只算 senior |
| 位置深度 | `/squad/depth` → `roster()` | 自动使用本队 |
| 合同风险 | `squad_development.risk_center` → `roster()` | 自动使用本队 |
| 球探中心 | `club_context` / 球员查询 | 使用统一上下文 |
| 球员搜索 | 提供本队筛选 | 使用 `user_club_id` |
| 球员详情 | 读取 `player_instances.club_id` | 本队归属已正确 |
| 球员对比 | `club_context` | 使用统一上下文 |
| 转会雷达 / 推荐 | `club_context` + `roster()` | 自动使用本队阵容与缺口 |
| 转会历史 | 本队买入/卖出判定 | 依赖俱乐部归属，本次已修复 |
| AI 转会总监 | `club_context` + `roster()` | 自动读取本队阵容 |
| 阵容深度分析 | `roster()` | 一线队口径已修正 |
| 合同风险 | `roster()` | 同上 |
| 球队预算 | 财务模块（真实可读字段） | 不伪造 |
| 收藏球员 | 与本队阵容关联 | 使用统一本队 |
| 报告/导出 | `club_context` | 使用正确本队身份 |

## 3. 前端

- `SquadView.vue` 一直支持自动 `GET /squad/club`；
- 本队为空时保留手动选择作为**其他俱乐部分析**的兜底；
- 本队识别成功后不再要求手动选择；
- 手动查看其他俱乐部不会修改 `fm_saves.user_club_id`。

## 4. 未改动但受影响的模块

以下模块只依赖 `club_context` / `roster` 的返回值，本次不修改其业务逻辑：

- 球探推荐、转会雷达、AI 总监、报告导出。

它们会自动获得正确的本队，因为底层数据已经修复。实际页面点击验收见
`real-fm27-validation.md` 的“未执行项”。
