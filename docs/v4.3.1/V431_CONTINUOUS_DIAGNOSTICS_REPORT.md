# V4.3.1 持续阵容智能诊断报告

日期：2026-11-29

## 一、结论

| 项目 | 状态 |
| --- | --- |
| 诊断指纹升级（内容而非数量） | PASS |
| 合同/工资/能力变化触发 | PASS（自动化） |
| 无关数据变化不触发全量分析 | PASS（自动化） |
| 重复事件只处理一次 | PASS（指纹幂等） |
| 俱乐部切换触发完整新球队诊断 | PASS（自动化） |
| 伤病/停赛变化 | PARTIAL（Reader 不提供该字段） |
| 诊断失败重试保留旧结果 | PARTIAL（依赖事务，未做故障注入测试） |
| 性能（不每秒全量扫描） | PASS（指纹未变直接返回） |

## 二、旧指纹的问题

V4.3 的 `squad-diagnostics-1` 只比较：俱乐部、经理区间、游戏日期、快照数量、日期来源。它无法识别：

- 合同到期日从 2029 变为 2027，但数据库行数不变；
- 工资从 4 万变 9.5 万；
- 能力/年龄/位置变化；
- 战术权重模板变化。

## 三、新指纹（`squad-diagnostics-2`）

`_collect_inputs()` 现在包含 6 个内容模块摘要 + 战术摘要：

| 模块 | 内容 | 受影响章节 |
| --- | --- | --- |
| `squad` | 球员实例 + 位置 | structure / depth / tactical_fit / opportunities |
| `ability` | CA / PA / 年龄 | ability / depth / opportunities |
| `contracts` | 合同到期日 | contracts / depth |
| `wages` | 工资 | wages |
| `availability` | 出场时间 / 出场数（伤病缺失） | depth / opportunities |
| `market` | 身价 | contracts / opportunities |
| `tactics` | 战术权重模板（关键字段 + 是否默认） | tactical_fit |

指纹 = `sha256(canonical(inputs))`，并写入：

- `inputs.roster_digest`（兼容旧报告）
- `inputs.module_digests`（逐模块）
- `inputs.unavailable_signals = ["injury", "suspension"]`（如实声明缺口）

诊断输出新增：

- `payload.manager`（当前经理身份）
- `payload.career_spell_id`
- `payload.data_version`
- `payload.diagnostic_version`
- `payload.affected_modules` / `payload.affected_sections`
- `changes.changed_modules` / `affected_modules` / `affected_sections`

缓存键语义等价于：`save_id + manager_identity(区间) + club_identity + data_version + diagnostic_version`。

## 四、增量与去重

- **指纹未变**：直接返回上一份快照，不写新行、不重算（`created=false`）。
- **指纹变化**：只计算受影响章节的差异，输出 `changed_modules` 与 `affected_sections`。
- **重复事件**：同一内容再次导入时 `observed_at` 不同但内容摘要相同；指纹不变，不新增诊断。
- **无关俱乐部变化**：只统计本队快照与模块摘要，其他俱乐部变化不触发。
- **俱乐部切换**：`career_spell_id` 变化 → 指纹必变 → 触发完整新球队诊断。

## 五、验收测试

| 编号 | 场景 | 状态 | 证据 |
| --- | --- | --- | --- |
| DG01 | 球员加盟 | PASS | structure/depth 变化 |
| DG02 | 球员离队 | PASS | 深度与结构章节变化 |
| DG03 | 球员受伤 | PARTIAL / BLOCKED | Reader 无伤病字段，显式写入 `unavailable_signals` |
| DG04 | 合同变化 | PASS | 合同 2029→2027，`affected_modules=["contracts"]` |
| DG05 | 工资变化 | PASS | 40k→95k，`affected_modules=["wages"]` |
| DG06 | 能力变化 | PASS | CA/PA 纳入 `ability` 摘要 |
| DG07 | 战术变化 | PASS（代码） | 模板摘要变化 → `tactical_fit` |
| DG08 | 无关数据变化不触发 | PASS | 仅其他俱乐部球员变化，诊断条数不变 |
| DG09 | 重复事件只处理一次 | PASS | 重复捕获不新增 |
| DG10 | 诊断失败重试保留旧结果 | PARTIAL | 写库在单事务末尾；未做故障注入 |
| DG11 | 俱乐部切换完整诊断 | PASS | 切换后新快照俱乐部为 B |
| DG12 | 离线保留旧结果并标记过期 | PASS | `diagnosis_status.stale` 与 `last_analyzed_at` |

自动化：`test_v431_identity_and_diagnostics.py` + `test_v43_diagnostics.py` 全部通过（含新增 4 项内容指纹测试）。

## 六、性能与边界

- 指纹计算只查询最新快照的有限列，不做全表逐球员分析。
- 内容未变时零写入、零重算，满足“不能每秒全量扫描”。
- 真实 52,348 人名库上，中文名解析为内存字典查找；诊断只针对本队阵容。
- 伤病/停赛数据缺失时不补 0，不伪造可用性。

## 七、结论

持续诊断已从“数量/日期触发”升级为“内容指纹触发”，能识别合同、工资、能力、位置、战术与球员进出变化，并给出受影响模块；伤病与故障注入仍为 PARTIAL。
