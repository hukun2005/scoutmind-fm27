# 当前用户经理识别（V4.5.7）

## 1. 数据来源

读取器在 FMSuperScout 内核中按 FM27 的 `HumanManager` 类布局识别人类经理：

- 类偏移：`HUMAN_MANAGER_OFFSET = 0x440`（`third_party/FMSuperScout/src/Fields.cs`）
- 三处类匹配：本次真实内存中匹配到 3 个候选对象
- 每个候选提供：person 地址、`person + OBJ_DUNI`（稳定 UID）、姓名、合同、球队

## 2. 选择规则（不猜测）

记录到 `managers` 的候选可能有占位名或没有合同。选择顺序：

1. 有本队（团队经理指针命中）且姓名非占位；
2. 有可读俱乐部且姓名非占位；
3. 有可读俱乐部；
4. 姓名非占位；
5. 否则第一条。

占位名定义：`^\(.+\)$`，例如 `(260273002)`、`(emmahunt2791)`。真实环境中这两条没有合同、
没有俱乐部，会被跳过，最终识别为：

```
ManagerName = "kun hu"
ManagerUid = 2002090505
```

## 3. 与俱乐部的关联

`person → PERO_FULL_CONTRACT → CON_TEAM → TEAM_CLUB`

真实探测：

```
manager person uid = 2002090505
contract          = 0x2033B33EF30
team              = 0x20325A58E40
club              = 0x2032084C810
club name         = 埃弗顿足球俱乐部
```

## 4. 多人类经理（网络存档）

如果人类经理去重后存在 **多个不同俱乐部**：

- `HumanManagers.Count > 1`；
- 读取器明确将 `MyClub`、`ManagerName`、`ManagerUid` 置空；
- 不按内存顺序或姓名排序猜一个；
- 后端保持 `club_identification_status=CLUB_UNRESOLVED`，由用户在设置中选择。

本次真实存档只有 1 个有效人类经理（`kun hu`），其余两个是占位名且无合同，因此不受影响。

## 5. 状态

| 状态 | 触发条件 |
|---|---|
| MANAGER_IDENTIFIED | 经理身份证据可用且 `club_context` 判定为 VERIFIED |
| MANAGER_DETECTED | 读到了姓名，但身份状态未完全验证 |
| MANAGER_UNRESOLVED | 无姓名或无有效任职俱乐部 |

`club_context.build()` 的 `manager_identification_status` 由 `manager_career.manager_identity_state`
统一给出，前端不自行推断。

## 6. 未使用（禁止）的推断方式

- 不按俱乐部名称猜经理；
- 不按存档名猜经理；
- 不按历史执教俱乐部猜当前俱乐部；
- 不把占位 ID 当姓名；
- 不把 AI 经理当用户经理。
