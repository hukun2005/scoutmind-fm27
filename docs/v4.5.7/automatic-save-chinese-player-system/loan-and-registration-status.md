# 租借与注册归属状态

## 1. 状态定义

| `loan_status` | 含义 | 阵容计算 |
|---|---|---|
| `permanent` | 正常效力，注册归属 = 当前俱乐部 | 计入当前俱乐部 |
| `loaned_in` | 注册归属在其他俱乐部，目前租借到当前俱乐部 | 计入当前俱乐部可用阵容，标记租借 |
| `loaned_out` | 注册归属在当前俱乐部，目前在租借目的俱乐部 | **不计入**当前俱乐部一线队，单列 `loans_out` |
| `free_agent` | 没有有效所属俱乐部 | 不计入任何球队 |

`SquadAssignment.loan_status` 与 `analytics` 输出使用同一枚举。

## 2. 判定实现

导入器 `importer.py::_loan_status`：

```python
ownership = record.ownership          # ownerClub / loanClub
if ownership is None or not ownership.parent_club_uid:
    return "permanent" if club_uid else "free_agent"
if not ownership.loan_club_uid or ownership.parent_club_uid == ownership.loan_club_uid:
    return "permanent"
if club_uid == ownership.loan_club_uid:
    return "loaned_in"
if club_uid == ownership.parent_club_uid:
    return "loaned_out"
return "unknown"
```

同时 `importer._upsert_loan` 在母俱乐部与租借俱乐部都存在时写入 `loan_records`
（母俱乐部、租借俱乐部、开始/结束日期、状态）。

## 3. 阵容统计

- `squad_overview.squad_size`：本队一线队（senior）人数，租借加盟计入。
- `composition.counts`：senior / reserve / youth / loaned_in / loaned_out / unknown。
- `loans_out`：`LoanRecord.parent_club_id == 本队` 的球员列表，包含中文名、租借俱乐部。

## 4. 实测

- 真实存档中 `ownerClub` 条目 558 条，全部落库为 `loaned_in` = 558、`loan_records` = 558。
- 本队（埃弗顿）当前外租 3 人：Reuben Gokah（剑桥联）、Amari Moses（弗利特伍德镇）、
  Justin Clarke（卢顿镇），不出现在 23 人一线队名单内。
- 本队当前没有租借加盟球员（`loaned_in = 0`）；全局 `loaned_in` 558 条分布在其他俱乐部，
  例如 Jesse Lingard（注册归属科林蒂安保利斯塔，目前效力拉普拉塔大学生）。

## 5. 限制

读取器当前没有提供租借开始/结束日期的精确来源，`loan_records` 的日期字段可能为空；
不以推测值填充。
