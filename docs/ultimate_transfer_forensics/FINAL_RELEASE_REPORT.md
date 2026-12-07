# FINAL RELEASE REPORT — FM27 历史转会费用与合同条款终极取证

- 分支：`feature/ultimate-transfer-forensics`
- 基线：`main@bfcaf21`
- 真实存档：布莱顿（2026-08-17）、埃弗顿（2027-08-24），FM `27.1.1+2511875`
- 证据目录：`docs/ultimate_transfer_forensics/evidence/`

## 0. 最终状态

**`READY_WITH_DECLARED_LIMITATIONS`**

- 已实现：滚动窗口内逐笔费用 + 条款 + 分期 + 二转分成 + 租借月费的真实恢复；
- 已实现：未完成报价/谈判/取消行进入永久原始账本；
- 已实现：未知费用不再写成 0；
- 已确认限制：**已结束且被 `transfer_man` 清理的旧窗口逐笔费用 `BLOCKED_BY_SOURCE`**；
- 未完成真实验收：游戏内新发生交易的实时捕获（`NOT_RUN`，不伪造）。

## 1. 是否真正找到了新的历史转会数据来源？

**是（部分），但要精确表述。**

- 找到的是 `transfer_man` 行内**逐笔费用字段**，并用两个独立来源交叉验证：
  - 交易日 vs `players.club_join_date` 一致率：布莱顿 97/97=100%，埃弗顿 881/897=98.22%；
  - `fee / transfer_value` 中位数 0.31 / 0.35，量级合理。
- 没有找到“第二个保存旧窗口逐笔费用的分区”。`trade_man` / `contract_man` / `news` 等均不可用（见矩阵）。
- 证据：`SAVE_FORMAT_DISCOVERY.md`、`evidence/*_forensics.json`。

## 2. 历史夏窗交易是否能够恢复逐笔费用？

- 布莱顿 2026 夏窗：**能**。3,171 笔已完成，351 笔真实费用，俱乐部→俱乐部覆盖率 **91.88%**。
- 埃弗顿 2027 夏窗：**能**。2027-05…08 共 11,515 行，1,203 笔真实费用。
- 更早的夏窗：**不能**（已清理）。

## 3. 历史冬窗交易是否能够恢复逐笔费用？

- 埃弗顿 2027 冬窗：**能**（2027-01/02 行存在，含费用）。
- 2025/2026 冬窗：**不能**（仅 19 行残留，非完整窗口）。

## 4. 是否能够恢复分期付款？

**能（部分验证）**：`INSTALLMENT` 条款 55（布莱顿）/ 400（埃弗顿），展开分期明细 147 / 1,078 行。
总额语义未在游戏界面逐笔复核，标 `PARTIALLY_VERIFIED`。

## 5. 是否能够恢复附加条款？

**能（滚动窗口内）**：
`APPEARANCE_FEE` 103/763，`INTERNATIONAL_APPEARANCE_FEE` 24/138，`EXTRA_BONUS` 32/125（语义未校准，UNVERIFIED）。
无条款块的行标 `NOT_STORED`，不当成“没有条款”。

## 6. 是否能够恢复租借及买断条件？

- 租借月费 `LOAN_MONTHLY_FEE`：36 / 274 条，`PARTIALLY_VERIFIED`（schema 36）。
- 强制/可选买断：条款块中有未来条款原始项，但语义未校准，**未标记为已验证买断金额**。
- 结论：租借费用部分可恢复；买断金额仍 `BLOCKED_BY_IMPLEMENTATION`（解析语义未校准）。

## 7. 是否能够恢复转售分成？

**能**：`SELL_ON_PROFIT_PERCENT` 33 / 216 条，0–100 百分比，`VERIFIED`。

## 8. 是否找到了运行时更完整的数据？

**没有**。游戏进程存在（`fm.exe` PID 14552），但没有经真实样本验证的交易对象布局，
只读能力探测返回 `BLOCKED`；未注入、未改内存。见 `RUNTIME_FORENSICS.md`。

## 9. 是否实现新闻和事件多来源关联？

- 新闻：**不可用**。`news` 抽样未发现可关联逐笔交易的金额文本（`transfer/million` 命中 0）。
- 多来源关联：已实现 UID + 买方/卖方 + 日期 + 原始行身份关联；日期已用加盟日交叉验证。
- 见 `NEWS_EVENT_RECONSTRUCTION.md`。

## 10. 是否已经建立永久交易账本？

**是**。`raw_transfer_observations` 追加式快照：
`observation_key = sha256(source_type|source_record_id|status|payload_hash)`；
重复扫描幂等，状态变化产生新快照，原始 JSON + SHA-256 保留。
本轮扩展到未完成报价：布莱顿 5,850 / 埃弗顿 18,177 条原始观测。

## 11. 是否能够自动捕获未来交易？

**代码链路已实现**（文件变化检测 + 增量入库 + 永久账本 + 健康状态）。
**真实游戏内新交易捕获未验收（NOT_RUN）**，需用户正常游戏产生真实交易后补测。

## 12. 是否能在用户正常玩游戏时后台工作？

设计上只读、单线程、不抢焦点、不模拟输入；文件指纹未变时毫秒级跳过。
真实游戏内并发与帧率影响 **NOT_MEASURED**。

## 13. 是否能够在应用重启后恢复？

- 账本与健康状态持久化在数据库；重启后可从数据库读取历史。
- “游戏重启后监控自动恢复”未真实验收（`NOT_RUN`）。

## 14. AI 是否只学习真实可信交易？

- 只有 `verification=VERIFIED` 且 `status=completed` 的记录才 `learning_eligible`；
- 未知费用为 NULL，不进入金额统计；
- `FREE_UNVERIFIED` 不再写 0；
- 未校准条款（`EXTRA_BONUS`）标 `UNVERIFIED`，不进入高可信条款学习。

## 15. 哪些历史数据确认无法恢复？

- 已被 `transfer_man` 清理的旧窗口**逐笔费用/条款**（布莱顿 2025–2026 更早窗口、埃弗顿 2025/2026 窗口）。
- `trade_man` / `contract_man` / `news` / `person_db_changes` 中的逐笔费用（无可用语义）。
- 运行时内存中的交易对象（无验证布局）。

## 16. 哪些问题仍然被游戏数据源限制？

- 存档基础货币**代码**未声明 → 金额只保留原值，不猜 GBP/EUR/USD；
- 旧窗口清理后不可回溯；
- 条款块缺失时无法证明“无条款”；
- 买断/未来条款语义未校准。

## 测试证据（真实执行）

- `cd backend; python -m pytest` → 全部测试通过（输出到 `100%`，进程退出码 `0`；`-q` 模式）。
- 新增专项测试：`backend/tests/test_v65_ultimate_transfer_forensics.py`（4 项通过）。
- 真实存档探针：`backend/scripts/ultimate_transfer_forensics_probe.py`（两份存档均成功输出 JSON）。

## 附：本轮代码改动| 文件 | 改动 |
|---|---|
| `backend/app/services/transfer_ledger/extractor.py` | 新增 `fee_state`；新增 `ObservationRecord`；捕获所有 kind 2/3 行 |
| `backend/app/services/transfer_ledger/repository.py` | 只允许已验证 FREE 写 0；未知费用 NULL；`raw_payload` 记录 `fee_state` |
| `backend/app/services/transfer_ledger/sync.py` | 原始账本改用 `observation_records` |
| `backend/app/services/fm27_transfer_forensics/constants.py` | 新增状态 0=NEGOTIATING / 5=AGREED（fmsave 证据） |
| `backend/app/services/raw_transfer_ledger.py` | `STATUS_MAP` 支持 `NEGOTIATING` |
| `backend/scripts/ultimate_transfer_forensics_probe.py` | 可复现取证探针 |
| `backend/tests/test_v65_ultimate_transfer_forensics.py` | 费用语义 / 报价捕获 / 未知不写 0 |
| `backend/tests/test_v455_global_integrity.py` | 修正 `FREE_UNVERIFIED` 断言 + 新增已验证免费转账 0 用例 |
