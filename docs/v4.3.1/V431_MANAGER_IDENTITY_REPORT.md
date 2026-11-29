# V4.3.1 Reader 经理身份识别报告

日期：2026-11-29

## 一、结论

| 项目 | 状态 |
| --- | --- |
| 自动识别当前玩家经理（真实 FM27） | **BLOCKED** |
| 自动识别当前任职俱乐部（Reader 上报 `user_club_uid`） | PASS（既有能力） |
| 身份状态机与安全降级 | PASS（自动化测试） |
| 手动确认不冒充自动识别 | PASS |
| 真实存档身份读取（文件稳定元数据） | PASS（既有 `SaveIdentityResolver`） |

## 二、Reader 技术审查

### 2.1 现有能力

- `ScoutMind.FMReader/Discovery/SaveIdentityModels.cs`：
  - `SaveIdentityResolver` 依据卷序列号 + FileId 生成稳定存档指纹，最高到 `VERIFIED` 需要用户确认。
  - 已定义 `CareerEvidence(ManagerName, UserClubName, UserClubUid)`，但**生产路径没有构造者**，只有测试构造。
- `ScanEnvelope` / `ScanPayload` 只输出 `user_club_uid`，没有 `manager_name`。
- `ScoutMind.FMReader/Integration/UpstreamDumpMapper.cs` 已知本队 UID，未知经理。
- 现有内存引擎定位的是球员/日期/字段证据，没有已定位的经理实体或姓名对象偏移。

### 2.2 为什么不直接读取经理内存

- 任务书禁止使用未经验证的内存偏移宣称可靠。
- 经理姓名可能由运行时本地化生成，且与俱乐部任职状态绑定；没有真实 FM27 断点/回溯证据前不能给出偏移。
- 强行猜测偏移会违反 Reader 只读安全与“不得伪造自动识别结果”。

### 2.3 已打通的真实链路（待 Reader 未来上报）

```
Reader 证据（SaveEvidence.metadata_json.detail.manager_name）
        ↓
manager_career.resolve_manager_from_evidence()
        ↓
经理任期区间（manager_career_spells）
        ↓
manager_identity_state()
        ↓
AI 总监上下文 / API
```

只要未来 Reader 在扫描或身份诊断中上报 `manager_name`，后端会把它写入任期区间并参与状态判定，无需改 API。

## 三、身份状态机（已实现）

`backend/app/services/manager_career.py::manager_identity_state()`：

| 状态 | 语义 | 触发条件 |
| --- | --- | --- |
| `VERIFIED` | 经理与俱乐部均有可信证据 | Reader 证据中的经理名 = 区间经理名，且俱乐部已解析 |
| `PENDING_CONFIRMATION` | 身份存在但证据不足 | 手动输入经理、俱乐部缺失、经理未验证 |
| `CHANGED` | 检测到任职变化 | 当前区间由 `club_switch` 开启（`transition` 字段） |
| `UNAVAILABLE` | 当前无法读取 | Reader 未提供经理名 |
| `CONFLICT` | 多个可信来源冲突 | 区间经理名 ≠ Reader 最新证据 |

返回字段：`save_id`、`state`、`transition`、`manager{name,status,source,confidence,verified,stable_id}`、`club`、`game_date`、`game_date_source`、`career_spell_id`、`spell_count`、`observed_at`、`evidence`、`conflicts`、`blocked_reasons`。

API：`GET /api/v1/squad/career` 新增 `identity` 字段；`POST /api/v1/squad/career/sync` 同步后返回 `identity`。

## 四、关键约束的落地

- **不通过球员所属俱乐部/历史记录猜测经理**：经理名只来自 `SaveEvidence.detail.manager_name` 或用户显式输入。
- **手动确认不冒充自动识别**：手动输入的经理状态为 `PENDING_CONFIRMATION`，`manager.verified=false`。
- **身份冲突不自动切换**：`CONFLICT` 时不执行自动俱乐部切换，返回 `blocked_reasons`。
- **Reader 断开安全降级**：读不到经理即 `UNAVAILABLE`，保留最后一次可信区间并标记原因。

## 五、验收测试

| 编号 | 场景 | 状态 | 证据 |
| --- | --- | --- | --- |
| ID01 | 正常连接 FM27 识别当前存档 | PASS（既有）/ 本轮 NOT_RUN | 沿用 `SaveIdentityResolver`，未在真实游戏重跑 |
| ID02 | 当前玩家经理 | BLOCKED（真实）/ PASS（证据路径） | 自动化测试注入 Reader 证据后 `VERIFIED` |
| ID03 | 当前任职俱乐部 | PASS（`user_club_uid`） | 导入测试与真实扫描既有能力 |
| ID04 | Reader 断开保留最后可信状态并标记过期 | PASS | `UNAVAILABLE` + `blocked_reasons` |
| ID05 | 身份信息缺失进入待确认 | PASS | 手动经理测试 |
| ID06 | 身份冲突不自动切换 | PASS | `CONFLICT` 测试 |
| ID07 | 存档切换重新识别 | PASS（既有）/ NOT_RUN（真实） | 存档指纹机制保留 |

自动化测试：`backend/tests/test_v431_identity_and_diagnostics.py` 中 5 项身份测试全部通过。

## 六、最小人工确认方案

1. 在 AI 总监身份区显示 `UNAVAILABLE` 与“Reader 未提供经理身份”。
2. 用户可通过 `POST /squad/career/sync?manager_name=<name>` 显式确认；状态变为 `PENDING_CONFIRMATION`，不显示为自动识别。
3. 俱乐部通过既有 `PUT /saves/{id}/user-club` 手动指定；该操作同时重建诊断上下文。

## 七、结论

身份状态机、证据路径、安全降级与人工确认均已实现并通过自动化测试；真实 FM27 经理名读取仍 **BLOCKED**，原因是 Reader 尚无经过验证的经理实体/姓名读取能力。
