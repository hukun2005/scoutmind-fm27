# V4.3 Baseline Architecture Audit（Phase 0）

> 任务书：《ScoutMind FM27 V4.3 LangGraph Agent 智能足球总监架构升级 + 跨赛季转会学习 + 持续阵容分析 + 执教俱乐部自动切换》
> 审查日期：2026-11-29
> 审查对象：`C:\Users\hukun\Desktop\FM27-v4-2`，当前分支 `feature/v4.2.1-real-data-performance` @ `14dcfa2`
> 审查方式：只读代码与数据库（未修改业务代码、未执行迁移）
> 状态口径：`PASS` / `PARTIAL` / `FAIL` / `NOT_RUN` / `BLOCKED`，无真实证据不写 PASS。

---

## 0. 结论摘要

| 审查问题 | 结论 | 状态 |
| --- | --- | --- |
| 当前分支是否已使用 LangGraph | **否**。`requirements.txt` 无 langgraph；`backend/app/agent_runtime/` 不存在 | FAIL（相对目标） |
| 是否存在可复用的 LangGraph 实现 | **存在**，在未合并分支 `feature/v3.3.3-01-langgraph-runtime`（PR #33，领先当前分支 10 个提交） | PASS |
| 是否已有 Agent 与工具调用 | 有：31 个确定性业务工具 + 27 个 LLM 白名单工具 + 单次规划执行 | PASS |
| 哪些能力已实现 | 阵容/深度/引援/估值/报价模拟/谈判记录/俱乐部画像/在线学习/存档身份与写入闸门/职业轨迹 | PASS |
| 哪些只有 Prompt 或规则 | 总监意图分类与全部结论组装；LLM 仅单次选择工具，无循环、无反思、无交叉验证 | PARTIAL |
| 哪些可直接复用 | analytics 全层、services 全层、tools.py、transfer_learning、save_identity/write_safety、currency、GameClock | PASS |
| 哪些模块需要重构 | 两套并行问答管线（director / service）、LLM 单次规划、无统一 State/Checkpoint、无经理任职模型 | PARTIAL |
| 是否存在重复数据模型/业务逻辑 | 有：双管线、双份答案持久化、多处金额格式化、多套价格统计口径、工具名清单漂移 | FAIL |
| 是否存在跨存档/跨俱乐部污染风险 | **有 5 处具体风险**（见 §8），其中确定性路径的 `instance_id` 越权可直接复现 | FAIL |

**Phase 0 总体判定：`PARTIAL`。**
架构盘点完成；但发现两个必须先决策的前置事实：

1. **LangGraph Runtime 已经写好但未合并**（PR #33）。V4.3 不应重写，应以此为基础合并/升级，否则直接违反任务书「禁止重复创建已有功能」。
2. **真实存档没有任何转会历史**（存档 2：0 条），且部署库缺少 V3.3.2-07/08 学习表。任务书 Phase 3/6 的「真实转会学习」在没有真实来源时只能标 `BLOCKED`，不得用演示存档（存档 1）冒充。

---

## 1. 审查范围与可复现命令

```powershell
cd C:\Users\hukun\Desktop\FM27-v4-2
git status --short
git branch -a
git log --oneline -5
git merge-base HEAD feature/v3.3.3-01-langgraph-runtime        # 5edc1ba
git rev-list --left-right --count HEAD...feature/v3.3.3-01-langgraph-runtime   # 54 / 10
git merge-tree --write-tree HEAD feature/v3.3.3-01-langgraph-runtime           # 2 个测试文件冲突
cd backend; python -m pytest --collect-only -q                  # 894 tests collected
git show feature/v3.3.3-01-langgraph-runtime:docs/v333/V3.3.3-01-REPORT.md
```

数据库实测（只读 `mode=ro`）：

- 本仓库 `backend/data/scoutmind.db`：**0 字节**，无表（仅占位；本仓库测试用临时库）。
- 桌面真实库 `C:\Users\hukun\Desktop\FM27\backend\data\scoutmind.db`：1,081,442,304 字节，`alembic_version = c3f5a1b7d9e2`。

---

## 2. 仓库与分支现状

| 项目 | 现状 |
| --- | --- |
| 当前分支 | `feature/v4.2.1-real-data-performance`，HEAD `14dcfa2` |
| 工作区 | 有未提交改动（上一任务「中文球员名」）：`backend/app/localization/`、`frontend/src/components/PlayerName.vue`、多页面、`live-reader/tools/.../Program.cs`、`scripts/build-*.ps1`、`tools/build_player_names_zh.py`、`docs/v4.2.5/PLAYER-NAME-INVESTIGATION.md`。**不得回滚/覆盖。** |
| 上游跟踪 | `origin/feature/v4.2.1-real-data-performance`；`main @ 8e78b1d`（PR #40 合并点） |
| 未合并的 LangGraph 分支 | `feature/v3.3.3-01-langgraph-runtime`（本地 + origin 均有），领先 HEAD 10 个提交、落后 54 个提交；与 HEAD 合并**仅 2 个测试文件冲突**：`test_v332_07_migration_roundtrip.py`、`test_v332_08_migration_roundtrip.py` |
| AGENTS.md | 已存在，约束：迁移必须 Alembic、不手改历史迁移；AI 工具服务端注入 `save_id`；不得用 Mock 冒充真实 Provider；状态必须 `PASS/PARTIAL/FAIL/NOT_RUN/BLOCKED` |

---

## 3. 当前分支的 AI Sporting Director 架构

### 3.1 实际调用链

```text
前端 AgentView.vue / DirectorView.vue
  ├─ /agent/conversations*  → routes_agent.ask → agents.service.answer_question()
  │                              ├─ 规则：planner.parse() → service._xxx() → tools.*()
  │                              └─ LLM ：llm_planner.plan_with_llm()（1 次）→ parse_plan → execute_plan(≤5)
  └─ /agent/director/ask    → agents.director.answer()
                                 ├─ classify()（中英关键词规则）
                                 └─ _gaps/_development/_sell/_plan/_watchlist/_age（确定性）
                                    └─ "general" 直接回落 service.answer_question()
```

- 两个并行入口、两套意图分类、两套 `_answer/_section/_table` 组装（`director.py` 与 `service.py` 各一份）。
- `director.py` 的 `classify()` 与 `planner.py` 的 `_kind()` 关键字表大量重叠但互不复用。
- LLM 只做「选工具 + 填参数」，无多步反思、无条件分支、无评审节点、无状态持久化。

### 3.2 工具层

`backend/app/agents/tools.py`（807 行）提供确定性工具，数字全部来自 analytics/services：

- 球员/阵容：`search_players`、`get_player_profile`、`get_player_history`、`get_squad_overview`、`analyze_position_depth`、`evaluate_player`、`compare_players`、`evaluate_role`、`get_player_growth_history`
- 转会/估值：`find_transfer_targets`、`get_transfer_price_stats`、`find_similar_transfers`、`estimate_transfer_value`、`simulate_transfer_offer`、`analyze_transfer_history`、`analyze_own_club_deal`、`generate_recruitment_report`
- 总监专有：`get_player_contract`、`get_player_transfer_history`、`get_club_transfer_history`、`get_transfer_clauses`、`get_club_financial_context`（明确返回「预算不可用」）、`calculate_transfer_valuation`、`generate_purchase_offers`、`generate_sale_offers`、`generate_loan_offers`、`get_transfer_opportunities`、`get_transfer_strategy_cases`、`record_negotiation_event`、`review_negotiation`

### 3.3 安全边界（当前分支已具备）

- `llm_planner.WRITE_TOOLS = {"record_negotiation"}`：自主规划器看不到写工具。
- `FORBIDDEN_ARGUMENTS = {save_id, fm_save_id, user_id, session_id}`：模型传入即 `PlannerError`。
- `_assert_tool_scope()`：LLM 路径下对 `instance_id/transfer_id/club_id/shortlist_id/candidate_id` 做存档归属校验。
- `_validate_arguments()`：JSON Schema 子集校验（类型/枚举/范围/长度/未知键，bool 不冒充 int，拒绝 NaN/Inf）。
- `SaveWriteGate` / `SaveSession` / `ImportJob.save_generation`：写入代次与旧任务隔离（导入侧）。
- `get_club_financial_context` 不编造预算；`_has_demo_data` 对 synthetic 数据加免责声明。

### 3.4 LLM 配置

`config.py` 中 `agent_llm_enabled / base_url / model / api_key / timeout / max_retries / 价格`；OpenAI 兼容 `/v1/chat/completions`，`response_format=json_object`，温度 0。未配置时明确降级为确定性规则并写 `llm_fallback`。

---

## 4. 关键发现：LangGraph 已实现但未合并

`feature/v3.3.3-01-langgraph-runtime`（PR #33，未合并）已交付：

| 内容 | 文件 | 说明 |
| --- | --- | --- |
| 依赖 | `requirements.txt` | `langgraph==1.2.24`、`langgraph-checkpoint-sqlite>=3.1,<4.0` |
| StateGraph 装配 | `app/agent_runtime/graph.py`（65 行） | `validate_scope → classify → plan → validate_plan → execute_step/review_results → (approval) → finalize_report` |
| 节点与条件边 | `app/agent_runtime/nodes.py`（702 行） | 循环上限 `agent_max_steps=8`、`agent_max_tool_calls=5` |
| 统一 State | `app/agent_runtime/state.py`（185 行） | `task_id/thread_id/user_id/save_id/save_generation/task_type/execution_plan/tool_results/.../execution_status` |
| 运行时入口 | `app/agent_runtime/runtime.py`（286 行） | 创建/执行/恢复/取消/启动恢复 |
| Checkpoint | `app/agent_runtime/checkpointer.py`（68 行） | 独立 `data/agent_checkpoints.db`（WAL）；PG 缺失时显式 `CHECKPOINT_UNSUPPORTED` |
| HITL | `app/agent_runtime/approval.py`（187 行） | 一次性、payload 哈希、代次绑定、TTL 600s、幂等 |
| 事件流 | `app/agent_runtime/events.py`（109 行） | 业务表 + `seq` 游标重放，供 SSE |
| 工具适配 | `app/agent_runtime/tool_adapter.py`（122 行） | 复用 `llm_planner.TOOL_SPECS` 与 `tools.py`，不重写业务 |
| Provider | `app/agent_runtime/model_provider.py`（308 行） | OpenAI 兼容 / 规则回退 / 测试 Mock |
| API | `app/api/routes_agent_tasks.py`（284 行） | `/agent/tasks*`、SSE、approve/reject/resume/cancel |
| 迁移 | `b8e4d1c7f2a9_v333_agent_runtime.py` | `agent_tasks` / `agent_task_events` / `agent_approvals` |
| 前端 | `AgentTaskPanel.vue`（614 行）+ `api/agentTasks.ts` + e2e | 任务面板、确认卡片、断线恢复 |
| 测试 | 5 个文件 24 条 | runtime core/checkpoint/api/migration/provider |

该分支报告记录（2026-11-28）：后端 876 收集 / 873 passed / 3 skipped；Playwright 69/69；GLM-4.7-Flash 真实单轮规划 PASS；真实 FM27 扫描 47,148 人 → 导入 47,106 人 → 真实任务返回真实候选 PASS。Windows 安装包实测 `NOT_RUN`。

**该实现的边界（决定 V4.3 仍需补什么）：**

- 单 Agent 的「计划—执行—评审」循环，**不是** Squad/Transfer/Scout/Tactical/Financial/Development 六个专业 Agent。
- **无 Subgraph、无多 Agent 协作、无交叉验证/决策审核**（报告 §9 明确写「多 Agent / Subgraph 未实现」）。
- 无跨赛季/跨存档市场知识层；沿用既有 per-save `transfer_learning`。
- 无经理身份与任职历史；无俱乐部自动切换。
- 无持续阵容诊断与增量触发。
- 无决策记录/交易复盘闭环（只有 `transfer_feedback` 与 `ai_reports` 的素材）。
- Provider 仅单轮规划，streaming `NOT_RUN`。

---

## 5. 数据模型与真实数据资产

### 5.1 与 V4.3 直接相关的既有表（`backend/app/models.py`）

| 领域 | 表 | 复用判断 |
| --- | --- | --- |
| 玩家/存档 | `fm_saves`（`user_club_id`、`user_club_source`）、`clubs`（`is_user_club`）、`player_instances`、`player_snapshots`（append-only，含 `game_date/club_id/ca/pa/wage/contract_end`） | 直接复用 |
| 转会 | `transfer_history`（status、`effective_fee` 可 NULL、`season`、条款字段）、`transfer_fee_components`、`transfer_sources`、`transfer_status_history` | 直接复用；**NULL 语义已正确** |
| 谈判 | `transfer_negotiations`、`negotiation_events`、`transfer_offers`、`transfer_feedback` | 复用（反馈表部署库缺失，见 5.3） |
| 学习 | `transfer_learning_sessions/events/activities`、`club_transfer_profiles` | 复用；**per-save，无跨存档层** |
| 阵容/战术 | `squad_assignments`、`tactical_profiles`、`player_availability`、`loan_records`、`player_statistics` | 复用 |
| AI 会话 | `agent_conversations`、`agent_messages`（`answer_json`）、`ai_reports`（`reliability_json/citations_json/tool_calls_json`） | 复用；存在重复持久化 |
| 身份/写入 | `save_identities`、`save_sessions`、`save_write_gates`、`save_identity_audit_events`、`identity_*` | 复用 |
| 算法版本 | `algorithm_versions`、`score_template_versions`、`player_scores` | 复用（Phase 6 审计基础） |

**缺失（V4.3 需新增）**：经理身份与任职历史、当前俱乐部任职上下文、阵容诊断快照/增量游标、AI 决策记录（建议—采纳—结果）、跨存档市场知识聚合。

### 5.2 真实库实测（存档级）

| 项 | 存档 1「演示存档」 | 存档 2「真实数据样本 FMSuperScout 2026-07-14」 |
| --- | --- | --- |
| `user_club_id` / 来源 | `NULL` / `NULL` | `17` / `manual` |
| 球员实例 | 50,457 | 54,570 |
| 快照 | 50,641 | 148,070 |
| 转会记录 | 151（completed 136、cancelled 5、pending 9、agreed 1；带金额 150；2024/25–2027/28） | **0** |
| `save_identities` | `unknown / unresolved` | `unknown / unresolved` |
| `tactical_profiles` | 5 | 5 |
| `player_availability` | 合计 198,711 | — |
| `agent_conversations` | 2 | 0 |
| `ai_reports` | 0 | 0 |

`docs/v4.2.3/FM27-REAL-DATA-ACCEPTANCE.md` 记录的真实扫描同样为 **转会记录 0、`meta.myClub` 为空、用户俱乐部 UID `null`**，游戏日期由赛程推导为 2028-03-04。

**结论：真实存档没有可学习的转会历史。** 跨赛季市场学习在真实数据上只能 `BLOCKED`（无来源）；演示存档 1 属 synthetic，按任务书与 `_has_demo_data` 规则不得作为真实验收依据。

### 5.3 部署库迁移落后

桌面真实库 `alembic_version = c3f5a1b7d9e2`，实测缺表：

- `transfer_feedback`（V3.3.2-07）
- `transfer_learning_sessions / transfer_learning_events / club_transfer_profiles / transfer_learning_activities`（V3.3.2-08）
- `agent_tasks / agent_task_events / agent_approvals`（V3.3.3-01，属于未合并分支）

即：**代码已有、桌面库未升级**。任何依赖这些表的 Phase 3/6 能力在真实桌面环境都会运行失败，必须先 `alembic upgrade head`（并遵守 AGENTS.md 的 PG16 校验要求）。

---

## 6. 前端现状

| 页面 | 行数 | 现状 |
| --- | --- | --- |
| `AgentView.vue` | 1,196 | 会话式问答：分析目标与范围、三态进度、可靠度标签、工具调用、球员卡、错误重试 |
| `DirectorView.vue` | 796 | 总监工作台：上下文、六大专题入口、结构化结论 |
| `TransferDirectorView.vue` | — | 转会总监：估值/报价/谈判/机会雷达 |
| `SaveIdentityView.vue` / `IdentityResolutionView.vue` / `PlayerIdentityCenterView.vue` | — | 存档/球员身份治理 |

**不存在**：`AgentTaskPanel.vue`（仅在未合并分支）、任务进度/确认卡/断线恢复的统一工作台、俱乐部切换上下文横幅。

前端路由已包含 `/agent`、`/director`、`/transfer-director`、`/save-identity` 等，无 V4.3 新菜单需求。

---

## 7. 测试与真实验收基线

| 项目 | 结果 | 状态 |
| --- | --- | --- |
| 当前分支后端用例收集 | **894 tests collected**（`backend`，Python 3.13） | PASS |
| 本次实跑 AI/Agent 相关子集 | `test_agent`、`test_sm007_sm009_agent`、`test_v332_director`、`test_v332_05_transfer_director`、`test_v332_07_learning`、`test_v332_08_online_learning`、`test_sm050_ai_tool_isolation`、`test_sm051_tool_schema_validation` → **89 passed / 0 failed** | PASS |
| 全量后端回归 | 本次未跑（历史分支报告 873 passed / 3 skipped @ 876；当前分支 894 收集） | NOT_RUN |
| 前端构建 | 本次未跑（历史记录 v4.2.5 起 `npm run build` 通过） | NOT_RUN |
| LangGraph Runtime 测试 | 仅在未合并分支，当前分支不存在 | NOT_RUN（当前分支） |
| 真实 Provider | 未合并分支记录 GLM-4.7-Flash 单轮 PASS；当前分支 `NOT_RUN` | PARTIAL |
| 真实 FM27 扫描/导入 | v4.2.3 文档 PASS（46,293 人，10.7s，导入 36.8 分钟）；转会 0 | PARTIAL |
| 真实转会学习/俱乐部切换 | 无真实转会数据；无经理识别实现 | BLOCKED |

---

## 8. 跨存档 / 跨俱乐部污染风险（逐条可定位）

| # | 风险 | 位置 | 严重度 |
| --- | --- | --- | --- |
| R1 | 确定性路径接受请求中的 `instance_id`，但 `get_player_profile / estimate_transfer_value / find_similar_transfers / get_player_growth_history` 均不接收 `save_id`，未校验归属 → 可读另一存档球员 | `agents/service.py` `answer_question(instance_id=...)` → `_valuation/_similar/_growth`；`agents/tools.py` 对应函数 | 高 |
| R2 | `director.answer()` 把 `instance_id` 透传给 `service.answer_question()`（仅 general 意图），继承 R1 | `agents/director.py#L162-171` | 高 |
| R3 | `analyze_own_club_deal(transfer_id)` 用转会自身 `fm_save_id` 重算，忽略调用方存档 | `agents/tools.py#L221-225`、`#L485-491` | 中 |
| R4 | `ai_reports` 只有 `fm_save_id` 无 `user_id`；同一存档下多用户可互相读取报告 | `models.py#L819-831`、`routes_agent.py#L238-270` | 中（本地单用户时低） |
| R5 | 无经理身份/任职历史；`fm_saves.user_club_id` 为手工单一事实源，切俱乐部只能靠人工改选，旧俱乐部数据仍在存档内，缺少「任职上下文」隔离与旧任务取消 | `models.py#FmSave`、`analytics/squad.py#user_club` | 高（Phase 5 核心） |
| R6 | `GameClock.reference_date()` 无游戏日期时回退电脑当天，若用于任职历史会违反「游戏内日期」要求 | `services/game_clock.py#L66-123` | 中 |

已正确隔离的部分：`AgentConversation` 同时按 `user_id + fm_save_id` 校验；LLM 路径 `_assert_tool_scope`；导入侧 `save_generation` 写入闸门；`roster()` 只取当前 `user_club_id` 的最新快照（切队后不会混合旧队名单）。

---

## 9. 九问逐条回答

1. **当前是否已经使用 LangGraph？**
   当前分支：**否**。未合并分支：**是**（`langgraph==1.2.24`）。

2. **当前 LangGraph 使用范围是什么？**
   仅存在于 `feature/v3.3.3-01-langgraph-runtime`：单 Agent 计划—执行—评审循环、HITL、Checkpoint、任务 API/SSE、3 张任务表。无 Subgraph、无多 Agent、无市场学习/阵容持续诊断/俱乐部切换/决策复盘。当前分支完全没有接入。

3. **是否已经存在 Agent 和工具调用？**
   有。确定性工具 31 个 + LLM 白名单 27 个；LLM 单次规划最多 5 次工具调用；规则回退完整。不是多 Agent。

4. **哪些能力已经实现？**
   阵容概览/位置深度/补强排序、引援推荐与候选、估值与相似成交、报价三方案模拟、谈判事件记录与复盘、俱乐部转会画像、机会雷达、在线学习（per-save）、存档身份/会话/写入代次、球员职业轨迹、可靠性分层（事实/计算/推断/不可得）、球员卡片与引用。

5. **哪些能力只有 Prompt 或规则实现？**
   总监六类意图与全部结论组装（`director.py` 关键词 + 固定模板）；问题解析（`planner.py` 正则）；「分析计划 / 选择 Agent / 交叉验证」目前不存在，LLM 只做一次工具选择。

6. **哪些功能可以直接复用？**
   `analytics/*`、`services/{transfer_learning,transfer_director,transfer_strategy,transfer_radar,save_identity,write_safety,game_clock,query_cache}`、`agents/tools.py`、`agents/llm_planner.py` 的校验/作用域、`agent_runtime`（合并后）、货币显示服务、Alembic 链。

7. **哪些模块需要重构？**
   - 合并 `feature/v3.3.3-01-langgraph-runtime` 作为编排底座（先解决 2 个迁移回环测试冲突）。
   - 把 `director.py` 的规则意图并入 `planner`，消除双管线。
   - 将 `agent_runtime` 的单 Agent 循环升级为「Orchestrator + 专业 Agent 子图 + Reviewer」。
   - 新增经理/任职/阵容诊断/决策记录四组模型与迁移。
   - 修复 R1–R3 的作用域校验。

8. **是否存在重复的数据模型和业务逻辑？**
   存在：
   - `AiReport` 与 `AgentMessage.answer_json` 对同一回答双写（`routes_agent.py#L162-180`）。
   - `director._answer/_section/_table` 与 `service._answer/_section/_table` 两套。
   - `_money()` 在 `tools.py` 与 `service.py` 各一份；前端 `utils/format.ts` 再一份。
   - 价格统计至少三套口径：`analytics/transfers.transfer_price_stats`、`services/transfer_strategy`、`services/transfer_learning` 聚合。
   - `tools.TOOL_NAMES`（31）与 `llm_planner.TOOL_SPECS`（27）无一致性校验，已出现漂移。

9. **是否存在跨存档、跨俱乐部上下文污染风险？**
   存在，见 §8：R1/R2（高，可越权读取其它存档球员）、R3（中，跨存档复盘）、R4（中，报告无 user 维度）、R5（高，无任职上下文，Phase 5 必解）、R6（中，电脑时间回退）。

---

## 10. 对 V4.3 各阶段的直接映射

| 阶段 | 现状 | 主要工作 | 不做什么 |
| --- | --- | --- | --- |
| Phase 1 Orchestrator | 分支已实现单 Agent Runtime | 合并分支；扩展 State（`manager_identity/club_identity/evidence/confidence/approval_required`）；补 timeout/cancel 与存档代次校验 | 不重写 graph/checkpointer/approval |
| Phase 2 专业 Agent | 不存在 | 在 Runtime 内新增 6 个专业子图 + Reviewer 节点；全部调用既有 tools/analytics | 不新建第二套工具层 |
| Phase 3 市场知识 | 有 per-save 在线学习与价格统计 | 新增跨存档知识聚合（只聚合 `completed` 且有金额样本）；补中位数/P25/P75/样本量/覆盖率/时间范围/来源/置信度；新赛季回退链 | 不重复存储原始球员数据；不用演示数据 |
| Phase 4 阵容智能 | 有一次性 `squad_overview/weakness` | 新增诊断快照、事件触发、增量重算、P0/P1/P2 建议、历史诊断 | 不全库重算 |
| Phase 5 俱乐部切换 | 有 `save_identity` 与 `user_club_id`，无经理 | 持久化经理身份/任职历史（游戏内日期）；Reader `CareerEvidence` 接入（目前仅类型定义与测试，无生产构造点）；A→B→A 上下文与旧任务隔离 | 不破坏 Reader 只读 |
| Phase 6 决策学习 | 有 `transfer_feedback`、`ai_reports`、`algorithm_versions` | 新增建议记录与结果追踪；区分拒绝/预算/谈判失败；算法版本审计 | 不允许 LLM 改评分参数 |
| Phase 7 前端 | AgentView/DirectorView | 复用分支的 `AgentTaskPanel`；工作台 10 项信息；业务化进度文案 | 不新增大量菜单 |
| Phase 8 验收 | 894 用例；真实库迁移落后 | 全量 pytest + build + 迁移 + 真实扫描；真实转会学习/切队标 `BLOCKED` | 不伪造 PASS |

---

## 11. Phase 0 交付状态与阻塞项

**已完成**

- 仓库/分支/工作区盘点，确认未合并 LangGraph 分支及其范围。
- 当前 AI 架构、工具清单、安全边界、双管线与重复逻辑盘点。
- 数据模型与真实库实测（含迁移落后、真实存档 0 转会）。
- 前端现状与测试基线（894 收集；AI 子集 89 passed）。
- 6 项跨存档/跨俱乐部污染风险定位到文件行号。

**阻塞/需决策**

| # | 事项 | 状态 | 需要的决策 |
| --- | --- | --- | --- |
| B1 | 是否以 `feature/v3.3.3-01-langgraph-runtime` 为基础合并进 V4.3 开发分支 | 待确认 | 建议合并（避免重写）；冲突仅 2 个测试文件 |
| B2 | 真实存档无转会历史，Phase 3/6 真实学习无法验证 | BLOCKED | 确认是否接受「能力实现 + 演示库测试 + 真实环境 NOT_RUN」口径 |
| B3 | 桌面库迁移落后（缺 07/08/agent_runtime 表） | BLOCKED | 是否允许在真实库副本上执行 `alembic upgrade head` 并验证 |
| B4 | 经理身份来源：Reader `CareerEvidence` 未在生产链路构造 | BLOCKED | 需扩展 Reader 输出或改用存档文件读取；不得破坏只读 |
| B5 | 执行环境：本仓库 `backend/data/scoutmind.db` 为 0 字节 | 已知 | 验收统一使用桌面库副本/临时库，禁止写真实库 |

**下一步（Phase 1 前置）**

1. 决策 B1；若合并，先在本分支创建 `feature/v4.3-langgraph-director`，合并分支并修复 2 个迁移回环测试。
2. 决策 B3；在真实库副本上跑 `alembic upgrade head` + 回环，验证 07/08/agent_runtime 表。
3. 按 §10 顺序进入 Phase 1，不跳过 Phase 2–8 的测试门槛。
