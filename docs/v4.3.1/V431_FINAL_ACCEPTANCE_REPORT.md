# V4.3.1 最终验收报告

日期：2026-11-29  
代码位置：`C:\Users\hukun\Desktop\FM27-v43`，分支 `feature/v4.3.1-chinese-identity-switch`  
基线提交：`24d9372`

## 一、总体结论

V4.3.1 的**可验证部分已完成**：真实游戏数据中文名接入、身份状态机、俱乐部切换编排、内容指纹持续诊断、AI 总监首屏与前端构建均落地并通过相应测试。  
**不可验证部分已明确降级**：真实 FM27 经理身份读取、真实 A→B→A 操作、游戏界面逐人姓名对照、Playwright 浏览器回归均未执行，标记 `BLOCKED` / `NOT_RUN`，不冒充 PASS。

## 二、阶段验收

| 阶段 | 内容 | 状态 | 关键证据 |
| --- | --- | --- | --- |
| Phase 0 | 仓库/PR/未提交工作审查与备份 | PASS | #42 包含 #41 全部 68 文件；中文姓名工作已备份到 `FM27-v431-backup\chinese-name-20261129-221004` |
| Phase 1 | 官方中文名 + 全局统一 | PASS（数据）/ NOT_RUN（界面） | 真实样本覆盖率 41.02%；14 项姓名/身份/诊断测试通过 |
| Phase 2 | 经理身份状态机 | PASS（自动化）/ BLOCKED（真实经理名） | 五状态机 + `/squad/career.identity` |
| Phase 3 | 俱乐部切换与任期历史 | PASS（自动化）/ BLOCKED（真实 A/B/A） | A→B→A 三段区间、切换自动重建诊断 |
| Phase 4 | 持续阵容诊断 | PASS（合同/工资/能力/位置/战术）/ PARTIAL（伤病） | `squad-diagnostics-2` 内容指纹 |
| Phase 5 | AI 总监前端 | PASS（构建 + Playwright 153） | `npm run build`、`vue-tsc --noEmit`、`npm run test:e2e` 均通过 |
| Phase 6 | 回归、真实数据、文档 | PASS（自动化）/ PARTIAL（真实环境项） | 全量 973 项：970 passed、3 skipped、0 failed |

## 三、真实数据验收（原库只读，写操作仅在副本）

原始库：`C:\Users\hukun\Desktop\FM27\backend\data\scoutmind.db`  
副本：`C:\Users\hukun\Desktop\FM27-v431-backup\scoutmind-v431-copy.db`

- 原始库 `LastWriteTime` 保持 `2026/11/29 15:25:09`，未被修改。
- 原始库 Alembic 版本：`c3f5a1b7d9e2`，尚无 V4.3 的 `squad_diagnostics` / `manager_career_spells` / `decision_records` 表。
- 副本升级到 `f7a8b9c0d1e2` 后执行真实读/诊断验证。

副本实测（save 2）：

```
经理身份状态：UNAVAILABLE（Reader 未提供经理名）
当前俱乐部：id=17  International Football Club
游戏日期：2026-07-14（来源 snapshot）
阵容人数：17    阵容评分：70.19
诊断版本：squad-diagnostics-2
数据指纹：1bf90863717aba0b…
风险位置：前腰 / 左边锋 / 左后卫 / 后腰
机会球员：George Akpabio / Alejandro Portal
重复捕获：created=false（内容未变，不重复写入）
```

原始库只读统计（save 2）：

```
球员实例 54,570
快照     148,070
俱乐部   62
转会表   不存在（V4.2 版本），真实转会和历史转会无法验证
经理证据 0（manager unknown）
```

结论：

- 真实阵容诊断、俱乐部识别、游戏日期、指纹幂等：**PASS（副本）**。
- 真实经理身份、真实转会/历史转会、真实 A/B/A：**BLOCKED**。
- 因原始库未迁移，直接对原库运行 V4.3 诊断会失败；本轮未对原库执行迁移。

## 四、中文姓名真实验收

```
不同姓名 52,348
官方中文名 21,475
覆盖率 41.02%
词典 exact 4,293 / shared 230,136 / first 1,001 / last 976
```

- 来源仅为游戏数据：`lang_db.dat`、比赛/球探录制、存档渲染缓存。
- 无 AI 翻译；缺失回退英文。
- 同名组真实存在（如 João Silva 12 人），身份仍由 `instance_id` 区分。
- 游戏界面逐人对照：`NOT_RUN`。

## 五、自动化测试

| 项目 | 结果 |
| --- | --- |
| 基线（改动前，`24d9372` + V4.3） | 951 collected / 948 passed / 3 skipped |
| 新增测试 | `test_v431_identity_and_diagnostics.py` 17 passed（含状态机修复）；`test_v429_player_name_zh.py` 5 passed |
| 相关回归 | `test_v43_manager_career.py`、`test_v43_diagnostics.py`、迁移往返等 63 passed |
| 全量 V4.3.1（状态机修复后） | **973 collected / 970 passed / 3 skipped / 0 failed**（退出码 0） |
| 前端构建 | `npm run build` PASS |
| 前端类型检查 | `vue-tsc --noEmit` PASS |
| Playwright | PASS（本地 153 项全部通过） |

> 说明：首次全量运行出现 1 项既有运行时 API 测试（`test_v333_runtime_api.py::test_create_task_runs_and_completes`）的顺序/负载相关偶发失败；该文件单独重跑 5/5 通过，随后全量重跑 0 失败。未通过修改产品代码掩盖该偶发问题。

## 六、明确未通过 / 不可验证项

| 项 | 状态 | 原因 |
| --- | --- | --- |
| 真实 FM27 经理姓名 | BLOCKED | Reader 无已验证的经理实体/姓名读取；`CareerEvidence` 无生产者 |
| 真实 A→B→A 俱乐部操作 | BLOCKED | 本次未启动真实游戏交互 |
| 真实转会 / 历史转会 | BLOCKED | 原库无 transfers 表与真实转会数据 |
| 伤病/停赛变化诊断 | PARTIAL | Reader 不提供该字段，已显式列入 `unavailable_signals` |
| 旧 Agent 任务结果发布级隔离 | PARTIAL | `agent_tasks` 无 `context_version` 列；诊断/决策按 `career_spell_id` 隔离 |
| 游戏界面中文名逐人对照 | NOT_RUN | 需人工在游戏内核对 |
| 真实 FM27 界面截图 | NOT_RUN | 本轮未执行真实游戏截图验收 |
| 球员 CSV 导出中文名 | PARTIAL | 项目无球员 CSV 导出；治理导出为身份复核字段 |

## 七、回滚与安全

- 本轮无 schema 变更，回滚到 `24d9372` 即可。
- 中文名可整体移除：删除 `backend/app/localization/` 与引用，英文原名不受影响。
- 未执行 `reset --hard`、`clean -fd`、强制推送、合并/关闭 PR。
- 未修改读者原有中文姓名工作区；仅在独立备份后复制到 V4.3.1 分支。

## 八、发布建议

可以发布为 **V4.3.1 Preview**，但必须在发布说明中明确：

1. 中文名覆盖率为真实游戏数据现状 41.02%，其余显示英文；
2. 经理身份自动识别仍为 BLOCKED，只能人工确认；
3. 真实 FM27 经理/切队/界面验收尚未执行；
4. 原库需用户显式迁移到 `f7a8b9c0d1e2` 后才能使用 V4.3 诊断能力。

不得声明“V4.3.1 全部真实环境 PASS”。
