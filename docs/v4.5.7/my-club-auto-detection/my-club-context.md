# 统一 MyClubContext 设计（V4.5.7）

## 1. 唯一入口

`backend/app/services/club_context.py::build(session, save_id)` 是后端唯一本队上下文。
所有依赖本队的模块通过它（或它提供的版本函数）读取，不允许各自查询并猜测俱乐部。

## 2. 新增/强化字段

在原有字段基础上增加：

| 字段 | 含义 |
|---|---|
| `manager_identification_status` | `MANAGER_IDENTIFIED / MANAGER_DETECTED / MANAGER_UNRESOLVED` |
| `club_identification_status` | `CLUB_IDENTIFIED / CLUB_UNRESOLVED` |
| `squad_sync_status` | `SQUAD_READY / PARTIAL_DATA / SQUAD_EMPTY / SQUAD_NOT_AVAILABLE` |
| `squad_last_synced_at` | 本队阵容归属最近观测时间 |
| `squad.total` / `squad.counts` | 一线队/预备/青年队人数 |
| `compatibility_status` | 当前构建的兼容性状态（有构建号时） |
| `compatibility` | 完整兼容性描述（可同步、插件版本、验证时间等） |

原有字段保持不变：`save`、`manager`、`club`、`league`、`season`、`game_date`、
`career_spell`、`context_version`、`data_version`、`diagnostics`、`last_sync`、`warnings`。

## 3. 真实输出

```json
{
  "manager_identification_status": "MANAGER_IDENTIFIED",
  "club_identification_status": "CLUB_IDENTIFIED",
  "squad_sync_status": "SQUAD_READY",
  "squad_last_synced_at": "2026-12-05T14:33:43",
  "squad": {"total": 67, "counts": {"senior": 23, "youth": 44}},
  "club": {"name": "埃弗顿足球俱乐部", "league": "英格兰超级联赛"},
  "manager": {"name": "kun hu", "status": "known"}
}
```

## 4. 版本与隔离

- `context_version` 由身份信号组成：存档代次、经理任期、俱乐部、经理状态；
- `data_version` 由阵容/合同/工资/可用性等模块摘要组成；
- 存档切换/经理变化/俱乐部变化都会改变 `context_version`；
- 后台任务可绑定 `context_version`，过期结果不得写回（`is_stale`）。

## 5. 缺失处理

- 没有本队：`club=null`，`club_identification_status=CLUB_UNRESOLVED`，并写入 warning；
- 阵容为空：`SQUAD_EMPTY`，warning 明确“阵容归属尚未读取”；
- 只有部分梯队：`PARTIAL_DATA`，不把缺失的一线队当成 0；
- 兼容性未通过：`compatibility_status` 保持真实状态，`can_sync=false`，不伪造本队。
