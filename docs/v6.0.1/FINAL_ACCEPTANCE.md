# V6.0.1 最终验收

- 分支：`feature/v6.0.1-market-closure`
- PR：https://github.com/hukun2005/scoutmind-fm27/pull/71
- 基线 main：`45de2c0cf7639d22d52f6d9312c61ca873892030`
- 状态口径：PASS / PARTIAL / FAIL / NOT_RUN / BLOCKED

## 核心能力

| 验收项 | 状态 | 证据 |
| --- | --- | --- |
| 最近已结束夏窗识别 | PASS | 2026/27，2026-06-14→2026-09-01 |
| 最近已结束冬窗识别 | PASS | 2026/27，2027-01-01→2027-02-02（赛季标签已与 `season_for_date()` 对齐） |
| 窗口国家来源 | PASS | 真实存档经理俱乐部 nation_id=139 → England（不再依赖未识别的存档范围） |
| `include_open=False` | PASS | 测试 + 真实日期 |
| 未识别范围 UNKNOWN | PASS | 不再填参考日期 |
| 可信游戏日期 | PASS | 存档日期 2027-08-24；窗口写入 `SAVE_VERIFIED_GAME_DATE` |
| 双窗口范围明确 | PARTIAL | 窗口日期明确，但窗口内仅 1 + 8 条 |
| 完整历史页面全部处理 | BLOCKED_BY_SOURCE | `transfer_man` 是滚动/未来列表，不保留完整多年历史 |
| 真实交易可追溯 | PASS | 11,779 条；事件含 transfer_id/source_record_id |
| 完整条款处理 | PASS | 1,916 条款，940 笔交易 |
| 未知字段不伪造 | PASS | fee 未披露保持 NULL；币种 UNKNOWN |
| AI 正式学习准入 | PASS | 10,659 条 VERIFIED+completed |
| AI 实际使用学习样本 | PARTIAL | 引擎已接收并更新画像；未做推荐结果逐条召回证明 |
| 同存档不重复初始化 | PASS | COMPLETED 跳过 + 测试 |
| 存档隔离 | PASS | 每存档 cursor 状态 + 测试 |
| 后台增量学习 | PARTIAL | 端到端增量通过；游戏内新增交易未实测 |
| 不抢焦点/不操作游戏 | PASS | 仅只读文件 |
| 游戏日期/货币一致性 | PARTIAL | 日期可信；币种未识别，保持 UNKNOWN |
| 稳定性/性能 | PARTIAL | 58 秒解析已测；无游戏内 profiling |
| 后端完整回归（本地） | PASS | `pytest -q` 100%，exit 0（2026-12-05） |
| CI | PASS | run 47539009317：6 个 job + Quality Gate (required) 全绿 |
| Windows 安装包构建 | PASS | 6.0.1，193,247,828 字节，SHA256 `39ed015b...5bd430` |
| Windows 干净环境安装 | NOT_RUN | 见 `WINDOWS_RELEASE_ACCEPTANCE.md` |

## 本轮决定性修复

**真实存档升级到 FM27 27.1.1+2511875 / schema 36 后，原版本闸门直接关闭，AI 学习为 0。** 本轮登记该版本并给出本机真实样本证据，真实存档恢复为：

- 21,608 行全量遍历；
- 11,779 条交易入库；
- 10,659 条进入 AI 学习；
- 1,916 条条款、940 笔含条款交易。

**窗口范围与国家解析**：被动同步现在从真实存档的经理俱乐部 `nation_id` 解析国家（埃弗顿 → 139 → England），不再依赖可能缺失的经理生涯记录；同时修正了冬窗赛季标签（2027-01 的窗口属于 `2026/27`），旧库中同日期区间的错误标签会在重跑时原地修正而非新建重复窗口。

## 结论

- **核心数据闭环已打通**：真实存档 → 交易 → 条款 → 证据 → AI 学习 → 每存档初始化状态。
- **CI 已全绿**（run 47539009317，含 Quality Gate required）；安装包已按最终代码重建为 6.0.1。
- **仍不能声明正式发布**：干净环境安装/卸载、游戏内逐条交叉验证、游戏运行时卡顿测试均未执行。
- 两个历史窗口的真实样本只有 1 + 8 条，原因是数据源本身是滚动/未来账本；已如实标记 PARTIAL / BLOCKED_BY_SOURCE，没有伪造完整覆盖。

---

# 2026-12-06 动态历史窗口 + AI 初始学习验收

- 分支：`feature/v6.0.1-dynamic-windows`
- 状态口径：PASS / PARTIAL / FAIL / BLOCKED / NOT_RUN

## 决策

**READY_WITH_DECLARED_LIMITATIONS**

## 验收矩阵

| 项目 | 状态 | 证据 |
| --- | --- | --- |
| 动态识别夏窗/冬窗 | PASS | 8 个日期矩阵、结束边界、国家差异测试 |
| 禁止固定赛季/系统日期 | PASS | 无硬编码；日期缺失返回 `DATE_UNVERIFIED` |
| 只选已结束窗口 | PASS | 开放/未来窗口不选；结束日当天仍属开放 |
| 缺失规则显式状态 | PASS | `WINDOW_RULE_UNKNOWN`，不生成默认日期 |
| 每窗口独立学习批次 | PASS | `initialization.batches` 含计数/排除原因/条款/版本/来源 |
| 最近夏窗真实数据 | BLOCKED_BY_SOURCE（布莱顿）/ PARTIAL（埃弗顿 1 条） | `SUMMER_WINDOW_DATA_REPORT.md` |
| 最近冬窗真实数据 | BLOCKED_BY_SOURCE（布莱顿）/ PARTIAL（埃弗顿 8 条、9 条款） | `WINTER_WINDOW_DATA_REPORT.md` |
| 样本可追溯 | PASS | `learning_adjustment.sample_evidence` → event / transfer / source_record |
| 无样本显式回退 | PASS | 布莱顿与币种 UNKNOWN 均 `sample_size=0` 且给出原因 |
| 存档隔离/重复初始化 | PASS | 双存档测试、已完成存档 `skipped=true` |
| 增量学习不干扰游戏 | PASS（机制）/ NOT_RUN（自然新交易） | 只读快照；未操作游戏 |
| 前端窗口状态展示 | PASS（typecheck + build） | 市场学习面板显示批次、状态、进度、来源 |
| 全量后端测试 | 见 CI | 本地全量运行中；定向 40+ 项通过 |

## 本轮声明的限制

1. 布莱顿新存档不含两个已结束窗口的完整成交历史：`BLOCKED_BY_SOURCE`。
2. 埃弗顿窗口 9 条样本，但币种 UNKNOWN，金额学习不可用，逐球员调整显式回退。
3. 游戏内自然新增交易未发生：端到端 `NOT_RUN`。
4. 本轮未重建 Windows 安装包，安装/升级/卸载不在本轮范围。

## 本轮证据文件

- `DYNAMIC_WINDOW_SELECTION_REPORT.md`
- `HISTORICAL_TRANSFER_SOURCE_REPORT.md`
- `SUMMER_WINDOW_DATA_REPORT.md`
- `WINTER_WINDOW_DATA_REPORT.md`
- `AI_INITIAL_LEARNING_REPORT.md`
- `SAVE_ISOLATION_REPORT.md`

不伪造交易、不虚构日期、不猜测币种、不把 LLM 文本当样本。
