# V4.3.3 经理身份与当前俱乐部识别报告

日期：2026-11-30  
状态：**代码与自动化 = PASS**；**真实埃弗顿俱乐部阵容 = BLOCKED**（上游 `club=null`）；**真实 A→B→A 在扫描内俱乐部 = PASS（V4.3.2 真实环境已验）**。

## 1. 身份分离

| 概念 | 实现 | 事实 |
| --- | --- | --- |
| Manager Identity | `manager_career.resolve_manager_identity / manager_identity_state` | 只接受 Reader 证据中的 `manager_name/manager/human_manager`；占位 ID 在 Reader 与后端双重拒绝 |
| Current Club Identity | `club_context.identity_snapshot / resolve current club` | 优先 `save.user_club_id`，其次 `is_user_club`；**不按声望、人数、最近搜索猜测** |
| Career Spell | `manager_career.sync_career / current_spell` | A→B→A 每次切换新建任期，旧任期 `is_current=false` |
| Save Context | `/context/current` | 汇总存档、经理、俱乐部、联赛/赛季、游戏日期、context_version、data_version |

- 代码：[`backend/app/services/manager_career.py`](file:///C:/Users/hukun/Desktop/FM27/backend/app/services/manager_career.py#L120-L153)（俱乐部解析）、[`L267-L343`](file:///C:/Users/hukun/Desktop/FM27/backend/app/services/manager_career.py#L267-L343)（任期切换）、[`L369-L480`](file:///C:/Users/hukun/Desktop/FM27/backend/app/services/manager_career.py#L369-L480)（五状态机）。
- 上下文版本：[`backend/app/services/club_context.py`](file:///C:/Users/hukun/Desktop/FM27/backend/app/services/club_context.py#L55-L79)。

## 2. 状态词表映射（任务书要求 vs 现有实现）

| 任务书状态 | 现有实现 | 说明 |
| --- | --- | --- |
| VERIFIED | `VERIFIED` | Reader 证据与当前任期、俱乐部一致 |
| OBSERVED | `known`（`identity_state=VERIFIED` 前） | 读到名字但未完成验证时视为“已观察”，报告不写成 VERIFIED |
| MANUAL_CONFIRMED | `PENDING_CONFIRMATION`（手动路径） | 用户显式确认仍不等于 Reader 验证 |
| CONFLICT | `CONFLICT` / `CHANGED` | 俱乐部或姓名冲突 |
| UNKNOWN | `UNAVAILABLE` / `MANAGER_UNKNOWN` | 读不到、占位符、myClub 缺失 |

结论：语义齐全，但**命名与任务书不是一一对应**（TD-433-06）。本轮不重命名历史状态，避免破坏 API 兼容；报告与前端文案按上表解释。

## 3. 占位 ID 防御（真实样本）

- 北京国安存档上游只给 `(260273002)`：Reader 识别为占位 ID，不写 `manager` 块并告警；后端二次防御不落证据；`/context/current` 保持 `UNAVAILABLE`。
- 自动化：`backend/tests/test_v432_*`、`test_v43_manager_career.py` 覆盖。

## 4. Agent Context Fencing

- 创建任务时写入 `club_id / career_spell_id / context_version / data_version / manager_identity_status`（[`runtime.py L106-L137`](file:///C:/Users/hukun/Desktop/FM27/backend/app/agent_runtime/runtime.py#L106-L137)）。
- 恢复前 `is_stale` 检查（[`L176-L195`](file:///C:/Users/hukun/Desktop/FM27/backend/app/agent_runtime/runtime.py#L176-L195)）。
- `finalize_report` 上下文变化时写 `stale_context`，不写当前 `AiReport`（[`nodes.py L954-L975`](file:///C:/Users/hukun/Desktop/FM27/backend/app/agent_runtime/nodes.py#L954-L975)）。
- 本轮修复：终止状态与 `final_result_json` 同事务落库，避免“stale/complete 但无报告”的窗口。

## 5. 自动化覆盖

| 场景 | 状态 | 证据 |
| --- | --- | --- |
| A→B | PASS | `test_v43_manager_career.py`、`test_v432_context_and_fencing.py` |
| B→A | PASS | 同上（新任期，不复用旧区间） |
| A→B→A | PASS（自动化）/ PASS（V4.3.2 真实扫描内俱乐部） | 4 任期、3 次切换、诊断不继承 |
| 经理身份变化 | PASS | 状态机测试 |
| 存档变化 | PASS | `test_v432_release_scenarios.py::scenario_c` |
| 经理 ID 占位符 | PASS | Reader + 后端双重拒绝 |
| myClub 缺失 | PASS（不猜测） | 返回未确认，不按声望/人数选队 |
| 手动确认 | PASS | `PENDING_CONFIRMATION` 语义 |
| Reader 断开 | PASS（C# 生命周期） | `VerifiedLifecycleTests`、`LiveReaderSaveSwitchSafetyTests` |
| 旧任务延迟返回 | PASS | `stale_context` + 不写当前报告 |

`SIMULATED` 的自动化不计入真实环境验收；真实埃弗顿因上游不提供俱乐部名，保持 BLOCKED。

## 6. 结论与建议

1. 本轮无需新增身份模型；重点是保证“状态语义不被夸大”和“终止状态原子落库”。
2. 用户手动指定本队仍可用，但页面必须明确写“手动指定”，不能显示为自动识别（V4.3.2 已如此）。
3. 要把真实埃弗顿验证从 BLOCKED 变 PASS，需要上游在 `versionOk=true` 下提供俱乐部字段，或提供含俱乐部归属的真实导出。
