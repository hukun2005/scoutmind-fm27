# V4.3.3 架构审计

审计时间：2026-11-30  
审计基线：`origin/main` @ `6effa4a`（PR #45 / #46 合并后），工作区干净。  
工作分支：`feature/v4.3.3-real-data-intelligence`。  
状态口径：`PASS` / `PARTIAL` / `FAIL` / `NOT_RUN` / `BLOCKED`；未验证不写 PASS。

## 1. 仓库、CI 与测试基线

| 项目 | 事实 | 证据 |
| --- | --- | --- |
| main 最新提交 | `6effa4a Merge pull request #46 …` | `git log` |
| 开放 PR | #2/#3/#4/#5/#6/#20/#25/#34/#36/#37 均为 OPEN（历史分支，未合并） | `gh pr list` |
| 最近 CI（main, #45 合并）`46358488640` | **失败**：Playwright 1 失败 + Backend 1 失败 | `gh run view --log-failed` |
| 最近 CI（main, #46 合并）`46364963432` | **Playwright 再次失败**；其余 job 通过/进行中 | `gh run view --json` |
| 迁移 head | `c0d1e2f3a4b5` | `alembic heads` |
| 后端用例 | 1014 collected | `pytest --collect-only` |
| Playwright | 154 条（本分支新增 3 条后 157） | `frontend/tests/e2e` |
| 前端构建 | `vue-tsc --noEmit && vite build` 通过 | 本地执行 |

## 2. CI 失败的具体根因

### 2.1 Playwright：CA 下限在翻页/排序后丢失（P0）

- 失败用例：`frontend/tests/e2e/v4.0-03-players.spec.ts:568`「能力筛选：翻页与排序都保留 CA 下限」。
- 现象：`Expected: "85" / Received: null`，在第一步 `expectParam(calls, 'min_ca', '85')` 即超时。
- 本地复现：单测重复 5 次、整文件串行、清空 Vite 缓存冷启动均 **通过**；CI 两次复现失败。
- 根因判断：
  1. 数字筛选框只在 `change`（失焦/回车）时写入筛选状态；CI 冷启动时 Vite 的按需依赖优化会触发整页重载（`optimized dependencies changed. reloading`），重载会丢失页面内筛选状态，导致后续请求不再带 `min_ca`。
  2. 并发 worker 在冷启动 Vite 上争抢编译，叠加 30s 超时，放大了时序问题（本地全量并发跑亦出现 11 条无关用例超时，串行/单文件均通过）。
- 修复方向（见 tech debt TD-433-01）：筛选改为 `input` 即时写入 + 防抖请求；`vite.config.ts` 预打包大依赖消除运行时整页重载；Playwright 固定串行 worker；新增返回第一页/多条件/快速连续修改的回归用例。**不修改原断言、不删除用例**。

### 2.2 Backend：任务 completed 但报告为 None（P0）

- 失败用例：`backend/tests/test_v333_runtime_api.py::test_create_task_runs_and_completes`。
- 现象：`detail["report"]["mode"]` 抛 `TypeError: 'NoneType' object is not subscriptable`；轮询已看到 `status=completed`。
- 根因：`finalize_report` 先在自身事务里 `task.status = completed` 并 commit，而 `final_result_json` 由之后的 `runtime._persist → persistence.apply_state` 用另一个事务写入。CI 负载下轮询落在两次提交之间，读到“已完成但无报告”。
- 修复方向：在 `finalize_report` 的同一事务内写入 `final_result_json`（stale 分支同样处理），使终止状态与报告原子落库。

## 3. Backend 架构事实与缺口

### 3.1 Agent Runtime / Context Fencing

- 图拓扑与状态完整；`agent_tasks` 已绑定 `club_id / career_spell_id / context_version / data_version / manager_identity_status`（`runtime.py` 创建任务时写入）。
- 恢复前检查 `club_context.is_stale`；`finalize_report` 在上下文变化时写 `stale_context` 且不写当前 `AiReport`。
- 缺口：终止状态与报告非原子（2.2）；`finalize_report` 之外仍存在直接改 `task.status` 的路径，需审计一致性。

### 3.2 经理 / 俱乐部身份

- `manager_career.py`：五状态 `VERIFIED/PENDING_CONFIRMATION/CHANGED/UNAVAILABLE/CONFLICT`；`resolve_manager_from_evidence` 只接受 Reader 证据中的 `manager_name/manager/human_manager`，占位 ID 在 Reader 与后端双重拒绝。
- 俱乐部来源优先 `save.user_club_id`，其次 `is_user_club`；**不按声望/人数/最近搜索猜测**。
- 缺口：任务书要求的 `OBSERVED / MANUAL_CONFIRMED / UNKNOWN` 命名与现有 `PENDING_CONFIRMATION / UNAVAILABLE / CHANGED` 不是一一对应，需要映射层或明确说明；`myClub` 缺失时俱乐部身份只能 `BLOCKED`（真实埃弗顿不在数据集）。

### 3.3 转会与历史交易

- 上游 `third_party/FMSuperScout/src/Dumper.cs` 的 `ScanAgreedTransfers` 只扫“已达成未执行”协议；`UpstreamDumpMapper.cs` 固定 `transfers=[]`。
- 后端 `Transfer`（`transfer_history`）与协议 `TransferRecord` 已具备历史转会字段（类型/状态/日期/双方俱乐部/币种/费用/附加条款），`transfer_director` 已有按球员/俱乐部读取历史转会的出口。
- 结论：历史转会 **数据源缺口** 而非模型缺口；两个真实存档均 0 条 deal-records。详见 Phase 2 报告。

### 3.4 中文姓名

- V4.3.1 已建立真实游戏数据词典（`lang_db.dat` + 录制 + `.fm` 渲染缓存），真实样本覆盖率 41.02%，缺失回退英文、无 AI 翻译。
- V4.3.2 复测发现新存档库中 CJK 姓名 0 条：**词典未对新存档重建**，不是链路失效。
- 缺口：`tools/build_player_names_zh.py` 硬编码开发者绝对路径，不可移植；需参数化并在真实环境重建验证。

### 3.5 AI 总监 / 引援 / 可信度

- `/director/brief` 九段式、`/recruitment/needs`、七维适配、`/transfer/fit/{id}`、`/transfer/renewal/{id}`、`data_repair_records` 已存在。
- 缺口（已收敛）：LLM 默认关闭；V4.3.3 已在本地配置智谱 `glm-4-flash` 并完成真实联调（见 AI 总监报告）。历史转会缺失时不得生成确定性历史结论。

## 4. Frontend 架构事实与缺口

- 统一 `PlayerName.vue` + `utils/format.ts:playerDisplayName`（有中文优先 `zh · en`，缺失回退英文）。
- Premium Light tokens 已落地；`PlayersView` 已改为紧凑密度表 + 服务端筛选/排序/分页。
- 缺口：数字筛选依赖 `change`（见 2.1）；部分页面仍直接拼接姓名（需逐页核对）；筛选状态不落 URL，整页重载丢失。

## 5. Reader / Desktop

- `live-reader` 只读；`UpstreamDumpMapper` 已透传 `meta.manager`（V4.3.2 修复）。
- 缺口：历史转会与中文显示名不在 Reader 协议内；`versionOk=false`（按 27.0 假设解析 27.1）时俱乐部归属覆盖极低。

## 6. 结论与优先级

| 优先级 | 事项 |
| --- | --- |
| P0 | 修 2.1 / 2.2 两条 CI 红灯；补筛选状态回归用例 |
| P0 | 历史转会数据源调查与 BLOCKED/VERIFIED 报告；中文姓名工具可移植化 + 真实环境重建 |
| P1 | 经理/俱乐部状态映射与 A→B→A 自动化；AI 总监证据与降级边界 |
| P1 | 数据可信 8 状态统一、自动修复审计；引援需求与成本方案区分估算/真实 |
| P2 | 10 万级性能压测、索引审计、UI 响应式与空/错/部分/过期状态收口 |
| P2 | Windows 发布流程审计（不声称未经真实安装验证的结论） |
