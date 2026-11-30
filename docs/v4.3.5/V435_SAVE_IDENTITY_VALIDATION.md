# V4.3.5 Phase 2 — 存档身份与上下文隔离验证

## 1. 真实存档身份探测（REAL）

命令：`ScoutMind.LiveReader.exe save-identity --json`（只读，构建 26620374）

| 字段 | 实测 |
| --- | --- |
| `status` | `discovered` |
| `identity.fingerprint` | `si:v1:unresolved:26620374` |
| `identity.kind` | `unresolved` |
| `identity.confidence` | `low` |
| `identity.current_save_confirmed` | `false` |
| `identity.limitations` | `["AMBIGUOUS_SAVE_FILES"]` |
| `ambiguous` | `true` |
| `snapshot_eligible` | `false` |
| `automatic_snapshot_enabled` | `false` |
| 退出码 | `3`（无法唯一确定当前存档） |

候选存档目录：`Documents\Sports Interactive\Football Manager 27\games`，共 4 个 `.fm`：

| 文件 | 大小 |
| --- | ---: |
| `hu kun-埃弗顿.fm` | 176,237,086 |
| `last save overwrite backup.fm` | 176,253,693 |
| `hu kun-北京国安.fm` | 31,856,760 |
| `hu kun-大连英博.fm` | 31,407,695 |

判定原因（Reader 原文）：**存在多个可能的存档文件，无法唯一确定当前存档**；没有文件被游戏进程独占，因此无法用“被占用”这一运行时证据选出当前存档。

> 这是**安全行为**而非崩溃：Reader 选择拒绝给出稳定指纹，而不是猜一个。真实 A→B→A 需要游戏真正载入存档并（最好）出现可判定的运行时证据。

## 2. 自动化隔离（PASS，Phase 8 复跑）

| 场景 | 覆盖测试 |
| --- | --- |
| A 存档身份正确 | `test_save_isolation.py`、`test_identity_switch_regression.py` |
| 切 B 后上下文更新 | `test_identity_switch_regression.py` |
| B 不读 A 的球员/俱乐部/快照 | `test_save_isolation.py` |
| 不重复创建身份 / 不错误合并 | `test_v434_player_snapshot.py`、`test_unified_import_identity.py` |
| 不丢历史记录 | `test_v434_player_snapshot.py`（append-only） |
| Agent 任务与上下文隔离 | `test_v432_context_and_fencing.py`、`test_sm050_ai_tool_isolation.py` |

## 3. 真实 A→B→A（NOT_RUN，需要用户操作）

本轮真实流程：游戏进程处于开始界面/未载入存档（probe 仅 10 名球员，低于 20 阈值），
因此无法执行“载入 A → 载入 B → 回到 A”的真实切换。状态 **NOT_RUN**，不伪造证据。

复现步骤（待游戏载入后执行）：
1. 载入 `hu kun-埃弗顿.fm` → `save-identity --json` → `scan` → 导入。
2. 载入 `hu kun-北京国安.fm` → 同上。
3. 重新载入埃弗顿 → 同上；核对两份数据不互相覆盖、不共享球员实例/快照。

## 4. 真实风险评估（重要）

**未解析身份会导致跨存档混写风险（REAL 证据）**：
- `si:v1:unresolved:26620374` 只含构建号，任何同一构建下的不同生涯都会得到**相同指纹**。
- 在受控实验中，把“北京国安”和“埃弗顿”两份真实载荷导入同一个后端存档记录（未显式指定 save_id）时，
  导入器按“姓名 + 生日”回退匹配，产生了 **13,703 名 `players_updated`** —— 两份不同生涯的球员被关联到同一批身份。
- 这说明：当存档身份 unresolved 时，**自动导入必须被阻止或以显式用户选择为前提**；否则会违反“B 不读取 A 的球员实例”。

建议（本轮不擅自大改，仅记录为发布风险/P1）：
1. 导入前要求存档身份 `verified` 或用户显式选择存档文件/存档记录；
2. 把 `last save overwrite backup.fm` 明确标记为备份，不作为独立存档候选；
3. UI 在 `snapshot_eligible=false` 时禁用自动导入，并给出一句话原因。

## 5. 其他真实观察

- `%APPDATA%\ScoutMind FM27\data\scoutmind.db`（旧应用库，2026-11-29）中存在 **两个 `is_active=1`** 的存档记录（id=1、id=2）。需在 Phase 8 确认新代码不会产生多活跃存档（`/saves` 创建时会把旧 active 置 0）。
- 经理/俱乐部：真实 dump `user_club_uid=null`；埃弗顿经理名 `kun hu`（confidence=low），北京国安只有经理 ID。旧任职/跨俱乐部任职需要真实多次任职数据，本轮 **BLOCKED**。

## 6. 状态汇总

| 验收项 | 状态 |
| --- | --- |
| A→B→A 自动化测试 | PASS |
| 真实 A→B→A | NOT_RUN（游戏未载入存档） |
| 存档身份真实解析 | BLOCKED（AMBIGUOUS_SAVE_FILES） |
| 跨存档污染防护 | **FAIL/风险（unresolved 指纹可复用，已用真实载荷复现混写）** |
| 多活跃存档 | 待 Phase 8 复跑确认 |
