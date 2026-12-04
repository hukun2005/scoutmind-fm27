# 球员当前俱乐部解析

## 1. 数据来源

| 概念 | 来源 | 说明 |
|---|---|---|
| 当前效力俱乐部 | 读取器 `player.club` | 读取器按阵容/合同遍历得到的当前所在球队 |
| 注册归属（母俱乐部） | 读取器 `player.ownerClub` | 仅在 `ownerClub != club` 时输出（租借） |
| 租借记录 | `LoanRecord` | 导入器根据 `ownerClub` 与当前 `club` 生成 |
| 归属观测 | `PlayerAvailability.parent_club_id / loan_club_id` | 每次导入追加一条，按时间取最新 |

## 2. 计算规则（`analytics/players.py::_club_relation_fields`）

```
current_club_id    = instance.club_id
registered_club_id = availability.parent_club_id or current_club_id
loan_status        = free_agent   (current_club_id 为空)
                   | on_loan      (parent_club_id != current_club_id)
                   | permanent    (其余)
```

不推测：读取器没有给出 `ownerClub` 时，注册归属等于当前俱乐部，不会凭空出现第三方俱乐部。

## 3. API 输出

`GET /players`、`GET /players/{id}` 的每一行新增：

```json
{
  "current_club_id": 784,
  "current_club": "埃弗顿足球俱乐部",
  "registered_club_id": 784,
  "registered_club": "埃弗顿足球俱乐部",
  "loan_status": "permanent",
  "loan_club_id": null,
  "loan_club": null
}
```

租借球员示例（真实存档）：Jesse Lingard 目前效力拉普拉塔大学生，注册归属科林蒂安保利斯塔，
`loan_status = "on_loan"`。本队埃弗顿当前没有租借加盟球员（`loaned_in = 0`），有 3 名外租球员。

## 4. 前端展示

- 球员列表：俱乐部列显示当前俱乐部；“（租借）”标签 + 第二行“注册：母俱乐部”。
- 球员详情：`目前效力：X · 注册归属：Y · 租借中`。
- 自由球员：显示“自由球员”，不保留历史俱乐部。

## 5. 数据一致性

所有模块（球探中心、转会雷达、AI 转会总监、导出）复用同一套 `_club_relation_fields`，
不各自解析俱乐部。
