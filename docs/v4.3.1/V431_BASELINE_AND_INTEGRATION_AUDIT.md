# V4.3.1 基线审查与整合审计

日期：2026-11-29  
仓库：`C:\Users\hukun\Desktop\FM27-v43`  
工作分支：`feature/v4.3.1-chinese-identity-switch`（从 `24d9372` 新建，未改动 PR #42 分支）

## 一、远程与 PR 状态

| 项目 | 结果 |
| --- | --- |
| 远程 | `https://github.com/hukun2005/scoutmind-fm27.git` |
| `origin/main` | `8e78b1d`（PR #40 合并） |
| 当前工作分支 HEAD | `24d9372` `feat(v4.3): LangGraph AI 总监…` |
| PR #41 | OPEN，`feature/v4.2-intelligent-workspace` → `main`，MERGEABLE，14 个提交 |
| PR #42 | OPEN，`feature/v4.3-langgraph-director` → `main`，MERGEABLE，50 个提交 |
| 其他开放 PR | #37/#36/#34/#33/#25/#20/#6/#5/#4/#3/#2（历史链路，未处理） |

未执行任何关闭、合并、`reset --hard`、`clean -fd` 或强制推送。

## 二、PR #41 / #42 文件关系（实测）

```
PR #41 变更文件：68
PR #42 变更文件：220
两者重叠：68
仅 PR #41 有：0
PR #42 相对 main：220 files changed, 23,610 insertions(+), 482 deletions(-)
```

- `feature/v4.2-intelligent-workspace` 是 `feature/v4.3-langgraph-director` 的祖先（`git merge-base --is-ancestor` 返回 0）。
- `14dcfa2`（v4.2.5 最终报告）同样是当前分支祖先。
- 结论：**PR #42 完整包含 PR #41 的 68 个文件与 14 个提交**，不存在“仅 #41 有”的功能差异。按任务书 §2.2，优先保留集成后的 #42；不机械合并、不关闭 PR。

## 三、未提交中文姓名工作（已保护）

来源工作区：`C:\Users\hukun\Desktop\FM27-v4-2`（分支 `feature/v4.2.1-real-data-performance`，HEAD `14dcfa2`）。

未提交内容：

- 已修改 23 个文件：后端 analytics（players/squad/development/performance/transfers）、`routes_transfers.py`、前端 `PlayerName.vue`、`format.ts`、10 个视图、Reader Diag、构建脚本。
- 未跟踪 7 项：`backend/app/localization/`（解析器 + 2.6MB 词表）、`test_v429_player_name_zh.py`、`docs/v4.2.5/PLAYER-NAME-INVESTIGATION.md`、`tools/build_player_names_zh.py`、`docs/v4.3/V43_BASELINE_ARCHITECTURE_AUDIT.md`。

备份位置（已生成并可复核）：

```
C:\Users\hukun\Desktop\FM27-v431-backup\chinese-name-20261129-221004\
  tracked-changes.patch
  staged-changes.patch
  status.txt
  untracked\<原路径>
```

`docs/v4.3/V43_BASELINE_ARCHITECTURE_AUDIT.md` 与 V4.3 仓库已提交版本 SHA-256 完全一致（`C48505A3…EF288E`），无内容丢失。

## 四、已完成的代码（保留，不重写）

- V4.2：状态体系、数据分布、总监工作台、真实数据与性能、统一 `PlayerName`。
- V4.2.1–V4.2.8：真实数据性能、存档时钟、迁移备份、全局货币、统一姓名组件。
- V4.3：LangGraph Orchestrator、7 类专业 Agent、市场知识、阵容诊断、经理任期、决策学习、工作台。
- 迁移 head：`f7a8b9c0d1e2`；本轮不新增表，无需新迁移。

## 五、Reader 现状（审查结论）

- 只读内存/文件扫描；`ScanEnvelope` 提供 `user_club_uid`。
- `SaveIdentityModels.cs` 已定义 `CareerEvidence(ManagerName, UserClubName, UserClubUid)`，但**生产代码没有任何地方为它赋值**（仅测试构造）。
- 扫描载荷无 `manager_name` 字段；没有已定位的经理实体或姓名对象偏移。
- 因此：真实经理名无法由 Reader 提供；自动识别经理在真实 FM27 上 **BLOCKED**，只能使用既有 `SaveEvidence` 证据路径（若未来 Reader 上报）或用户显式确认。

## 六、本次实际修改范围

- 中文姓名：应用已备份工作；新增名称来源/验证元数据；补齐关注名单、AI 总监、导出显示路径。
- 经理身份：`manager_identity_state()` 五状态机 + `/api/v1/squad/career.identity`。
- 俱乐部切换：`sync_career_with_context()`，切换后自动重建诊断；`PUT /saves/{id}/user-club` 返回身份与诊断。
- 持续诊断：指纹升级到 `squad-diagnostics-2`，按模块内容摘要判定受影响章节。
- 前端 AI 总监：当前经理、俱乐部、游戏日期、身份状态、最近诊断、Top 3 问题与切换提示。
- 新增测试：`backend/tests/test_v431_identity_and_diagnostics.py`（13 项）。

## 七、测试基线

- V4.3 合并提交记录的基线：951 collected / 948 passed / 3 skipped。
- 本轮改动后相关模块定向回归：`test_v431_identity_and_diagnostics.py` 13 passed；`test_v43_manager_career.py`、`test_v43_diagnostics.py`、`test_v429_player_name_zh.py`、迁移往返共 17 passed。
- 前端 `npm run build`：PASS。
- 全量后端回归与 Playwright 结果见 `V431_FINAL_ACCEPTANCE_REPORT.md`。

## 八、结论

- 整合策略明确：以 PR #42 为唯一集成流，PR #41 无需单独合并。
- 中文姓名未提交工作已完整备份、应用并保留真实来源，没有覆盖或丢失。
- 真实 FM27 经理身份、真实 A/B/A、中文界面逐人对照均无法在本次环境验证，统一标记 `BLOCKED` / `NOT_RUN`。
