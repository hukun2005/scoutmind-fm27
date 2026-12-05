# V6.0.1 游戏日期与货币最终报告

- 验收时间：2026-12-06
- 状态口径：PASS / PARTIAL / FAIL / BLOCKED / NOT_RUN

## 游戏日期

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 真实存档日期 | PASS | 2027-08-24（fmsave 内部元数据，快照只读） |
| 0 点日期 | PASS | 日期以 `date` 保存，不含时刻，不存在 0:00 偏移 |
| 跨日/跨年 | PASS | 回归测试覆盖；窗口按日期而非时刻比较 |
| 存档切换 | PARTIAL | 每存档检查点与窗口状态隔离；今晚未实测 A→B→A 切换 |
| 窗口日期来源 | PASS | 只用可信存档日期（`SAVE_VERIFIED_GAME_DATE`），未用系统日期 |
| 冬窗赛季标签 | PASS | 2027-01 窗口 → 2026/27，与 `season_for_date()` 一致 |

## 货币

真实偏好文件：`C:\Users\hukun\AppData\Local\Sports Interactive\Football Manager 27\Preferences\version 6\selected_currency.xml`，`selected_currency_index=7`。

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| 读取游戏货币偏好 | PASS | index=7 成功读取，文件修改时间 2026-12-04 05:05Z |
| 索引→ISO 校准 | **BLOCKED** | 现有 VERIFIED 校准只适用于构建 `27.1.0+2505117`（EUR）；当前存档为 `27.1.1+2511875`，系统拒绝跨构建外推 |
| 偏好归属校验 | **BLOCKED** | 偏好文件 `last_saved_game` 为空，按跨存档隔离规则不能自动应用到某存档 |
| 自动应用结果 | FAIL（按设计） | 保持 `currency=UNKNOWN`，不写 EUR/GBP |
| 原始金额保留 | PASS | `fee_raw` 保留在交易与事件证据中 |
| 跨币种换算 | PASS（未发生） | 未做任何换算，未把 UNKNOWN 当 EUR |
| 手动声明货币 | NOT_RUN | 存在 `user_declared` 数据路径，未在 UI 实测 |

## 对 AI 学习的影响（必须明示）

- 币种 UNKNOWN 时，`transfer_learning` 将事件金额置空（V4.5.5 规则），只学习交易结构、条款频率与身份；
- 因此俱乐部画像的金额字段与价值比值没有样本，逐球员报价调整明确回退；
- 估值 `market_baseline` 仍按同一未识别单位统计 1,203 条样本并标注 `currency=UNKNOWN`，未与外部币种混算；
- 即使之后用户手动声明 EUR，已生成的历史学习事件不会自动补金额，需要重新解析/回填（当前未提供该回填操作）。

## 结论

- 日期：**PASS**。
- 货币自动识别：**BLOCKED**（构建不匹配 + 偏好文件无存档归属），产品行为正确地保持 UNKNOWN。
- 发布影响：这是**已声明的限制**，不影响数据真实性，但会限制金额类 AI 学习；不构成伪造风险。
