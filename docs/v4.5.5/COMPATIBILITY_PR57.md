# 与 PR #57 / PR #58 的兼容性报告

## 基线

- PR #57（V4.5.3-R1 转会账本）已合并，SHA `a99718d`。
- PR #58（V4.5.4 货币 + 双向学习）已合并，Main SHA `e4e378d`。
- 本分支从 `e4e378d` 创建，未从任何未合并分支拉取代码。

## 数据模型

本版本**没有新增数据库迁移**：

- 复用 `save_currency_profiles`（通过 `source=user_declared` 记录人工证据）；
- 复用 `currency_conversions`（归一化追溯）；
- 复用 `club_transfer_profiles.stats_json`（`ledger_bidirectional` 命名空间）；
- 复用 `passive_sync_states.checkpoint_json`（`transfer_ledger` 命名空间）。

因此不存在与 PR #57 的迁移冲突，也不需要回滚策略。

## 账本适配

所有跨版本读取仍通过 `transfer_ledger_adapter`：

- 合并前/后按运行时列与表存在与否切换；
- 不复制第二份转会账本；
- `transfer_clause_outcomes` / `transfer_payment_installments` 只在真实存在时标记可用。

## 未触碰的内容

- 未修改 PR #57 引入的 `transfer_ledger` 公开接口；
- 未修改 GitHub Branch Protection、Required Checks、Auto Merge；
- 未修改 PR #57 / #58 的 CI；
- 未直接 push main；
- 未删除或跳过既有测试。

## 行为兼容

| 旧行为 | 新行为 | 影响 |
| --- | --- | --- |
| 学习桥缺失币种默认 EUR | 缺失币种保持 UNKNOWN | 未知币种不再污染 EUR 统计 |
| 市场统计缺失币种默认 EUR | 归入 UNKNOWN 组 | 多种货币警告更准确 |
| 每次同步都解析整份存档 | 文件未变直接 UNCHANGED | 行为等价，性能更好 |
| 后台线程与手动 tick 可并发 | 单飞，冲突返回 BUSY | 避免重复读取 |

## 合并后检查清单

1. 拉取最新 Main；
2. 若账本模型新增列，`transfer_ledger_adapter.capabilities()` 会自动识别；
3. 重跑完整 CI；
4. 确认 `intelligence/audit` 的 `capabilities` 与数据库一致。
