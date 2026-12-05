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
