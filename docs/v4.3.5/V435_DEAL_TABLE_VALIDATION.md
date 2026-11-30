# V4.3.5 Phase 1.4 — 真实 Deal Table / agreed 转会验证

数据来源：真实 FM27 只读扫描载荷（2026-11-30，构建 26620374，Reader 0.1.0）。

## 1. 真实扫描结论（REAL）

| 存档 | `transfers` 数组 | `coverage.agreed_transfers` | `coverage.transfers` | 上游原文警告 |
| --- | ---: | --- | --- | --- |
| 埃弗顿（59,131 人） | 0 | `false` | `false` | `Transferakkoorden: 0 spelers (van 0 deal-records).` |
| 北京国安（18,614 人） | 0 | `false` | `false` | 同上（0 deal-records） |

即：**本次真实游戏内存中没有任何可读取的 Deal Table / 已同意转会记录**。上游读取器明确报告 “0 deal-records”。

## 2. 代码路径审查（静态）

| 检查项 | 结果 |
| --- | --- |
| Deal Table 读取是否实现 | 是，`UpstreamDumpMapper` 映射 `agreed_transfers`/`transfers` |
| agreed 与 completed 是否分离 | 是（V4.3.4 增加冲突标记，`status` 独立；不把 agreed 升级为 completed） |
| 金额缺失时是否为 NULL | 是（不得编造金额） |
| 重复扫描是否重复创建 | 既有幂等键（scan_id / operation_id / 唯一约束）覆盖 |
| 租借/永久/自由分类 | 依赖上游字段；本次无记录，无法做真实分类验证 |

## 3. 判定

| 验收项 | 状态 | 原因 |
| --- | --- | --- |
| 发现真实交易记录 | BLOCKED | 真实内存 0 deal-records |
| 正确识别 agreed 状态 | BLOCKED | 无真实样本 |
| 关联买方/卖方俱乐部 | BLOCKED | 无真实样本；且 99.66% 球员本身无俱乐部 |
| 区分租借/永久 | BLOCKED | 无真实样本 |
| 重复扫描不重复创建 | PASS（自动化） | 幂等测试 |
| 交易状态变化识别 | BLOCKED | 无真实样本 |
| agreed 不显示为 completed | PASS（代码 + 测试） | `test_v434_deal_table.py` 7 项 |

## 4. 结论

真实 Deal Table 读取在本机存档上不可用（上游 0 deal-records），因此 Phase 1.4 的真实交易验证为 **BLOCKED**，
不是 PASS。未向游戏写入任何数据以“制造”交易样本，也未编造任何转会金额或日期。

后续若上游在后续版本提供 deal 实体，需重新验证：agreed/completed 分离、买卖方俱乐部、租借/永久分类、金额 NULL 语义。
