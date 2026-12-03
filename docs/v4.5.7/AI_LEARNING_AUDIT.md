# V4.5.7 AI 学习质量审计

- 数据来源：真实存档升级副本（11,779 条账本）
- 审计时间：2026-12-03

## 一、学习事件

| 指标 | 数值 |
| --- | --- |
| 学习事件总数 | 10,659 |
| `learning_eligible=True` | 10,659 |
| 验证等级 | 全部 `CONFIRMED` |
| 重复事件 | 0（`(fm_save_id, event_key)` 唯一约束） |
| 待生效交易进入学习 | 0（pending 73 条全部排除） |
| 未验证交易进入学习 | 0（1,120 条 `PARTIALLY_VERIFIED` 全部排除） |
| 自由转会污染成交价 | 8,915 条 `free_unverified` 不满足 `VERIFIED`，全部排除 |
| 未知币种参与金额比较 | 否；`currency=UNKNOWN` 不参与跨币种统计 |
| 租借混入永久转会 | 否；`transfer_type=LOAN` 独立统计 |

## 二、门禁规则（代码）

- `learning_eligible = VERIFIED and transaction_status == completed
  and record_kind in (2, 3)`。
- 部分验证、未验证、待生效、非转会行均不得进入事实样本。
- AI 不能把部分验证自动升级为 `CONFIRMED`。
- 条款缺失时保留 `NOT_STORED`，不推断条款。

## 三、买方画像

统计维度：交易频率、球员年龄、位置偏好、金额区间、租借偏好、条款偏好、
议价行为。所有输出必须同时给出：

- 样本数量；
- 可信度（`VERIFIED` / `PARTIALLY_VERIFIED` / `UNVERIFIED` /
  `PREDICTED` / `INSUFFICIENT_SAMPLE`）；
- 币种与汇率日期（若发生跨币种展示）。

样本不足时返回 `INSUFFICIENT_SAMPLE`，不得用预测值填充。

## 四、卖方画像

统计维度：出售频率、出售年龄、位置分布、常见出售金额、分期使用率、
二转分成使用率、议价行为。规则与买方一致。

真实数据中：

- 分期条款 400 条、二转分成 216 条可作为卖方画像证据；
- 自由身/无卖方 8,920 条不进入卖方画像（缺失不是 0）；
- 缺失球员 UID 1,047 条不进入球员级画像。

## 五、学习可信度分层

| 级别 | 使用场景 |
| --- | --- |
| VERIFIED | 已完全验证的完成交易 |
| PARTIALLY_VERIFIED | 部分字段缺失，只作参考，不进入价格模型 |
| UNVERIFIED | 结构可读但语义未确认，只保存原值 |
| PREDICTED | 模型预测，单独存储，禁止混入事实库 |
| INSUFFICIENT_SAMPLE | 样本不足，明确展示 |

## 六、自动学习与恢复

- 新交易自动学习；已学习交易由事件键幂等，不重复。
- 条款更新会更新相关画像（事件追加，不覆盖历史）。
- 存档切换按 `fm_save_id` 隔离，不污染其他存档。
- 失败后从检查点恢复；不要求用户逐笔确认。

## 七、结论

| 项目 | 状态 |
| --- | --- |
| 交易去重 | VERIFIED |
| 待生效/未验证隔离 | VERIFIED |
| 自由转会价格隔离 | VERIFIED |
| 未知币种隔离 | VERIFIED |
| 条款进入画像 | PARTIALLY_VERIFIED（租借月费未界面复核） |
| 买卖双方画像样本与可信度展示 | VERIFIED（API/前端字段） |
| 真实数据学习事件 | VERIFIED（10,659 条） |
