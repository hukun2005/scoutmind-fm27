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

## 3. 真实 A→B→A（2026-12-01 复验）

游戏已载入埃弗顿存档后的实时结果：

| 步骤 | 结果 |
| --- | --- |
| `status` | Compatible，PID 86636，构建 26620374 |
| `probe` | **PASSED**（4.31 s，布局 FM27_1） |
| `scan` | **PASSED**：57,096 人，20.07 s，dump 98.6 MB，游戏内 2027-08-21 |
| `save-identity` | 仍 `unresolved` / `AMBIGUOUS_SAVE_FILES`（载入存档后 3 个候选文件仍无独占锁） |

真实数据 A→B→A（后端真实身份路径 `POST /saves/resolve`）：

| 步骤 | 结果 |
| --- | --- |
| A（埃弗顿）导入 | 59,130 人 / 59,130 快照，`27.1 / 26620374`，145.9 s |
| B（北京国安）导入 | 18,614 人 / 18,614 快照，`27.1 / 26620374`，45.8 s |
| 再次 resolve A | 返回 A，`created=false`，`active=true` |
| 隔离校验 | 姓名 `Lucas Alexandre` 在 A 命中 1、在 B 命中 **0** |
| 活跃存档 | 仅 A 为 active，B 自动置为 inactive |

结论：**数据级 A→B→A 隔离 PASS**（两份真实载荷不互相污染、单一 active、版本号正确）。
Reader 侧的“当前存档指纹”仍 BLOCKED：载入存档后 .fm 文件未被独占，无法从文件锁判定当前存档，这是设计上的安全拒绝。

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

- `%APPDATA%\ScoutMind FM27\data\scoutmind.db`（旧应用库，2026-11-29）中存在 **两个 `is_active=1`** 的存档记录（id=1、id=2）。当前代码 `create_save` / `resolve_save` 都会先把其它存档置为 inactive，本轮 A→B→A 实测仅剩一个 active（B 自动 inactive）。旧库双 active 属历史数据，非当前缺陷。
- 经理/俱乐部：真实 dump `user_club_uid=null`；埃弗顿经理名 `kun hu`（confidence=low），北京国安只有经理 ID。旧任职/跨俱乐部任职需要真实多次任职数据，本轮 **BLOCKED**。

## 6. 状态汇总

| 验收项 | 状态 |
| --- | --- |
| A→B→A 自动化测试 | PASS |
| 真实数据 A→B→A 隔离（resolve 路径） | **PASS**（真实两份载荷，互不污染，单一 active） |
| 真实 Reader 载入后 probe/scan | PASS（4.31 s / 20.07 s，57,096 人） |
| 存档身份真实解析 | BLOCKED（载入后仍 AMBIGUOUS_SAVE_FILES） |
| 跨存档污染防护 | 数据层 PASS；Reader 身份层仍为风险（unresolved 指纹可复用） |
| 多活跃存档 | PASS（当前代码唯一 active；旧库双 active 为历史） |
