# V4.4.1 未来交易持续监控

## 目标

初始化完成后，随游戏推进持续积累当前存档的真实交易经验，并与初始全球市场知识合并。

## 事件生命周期

`app/services/transfer_event_state.py` 实现统一状态机：

```
OBSERVED → CANDIDATE → AGREED → VERIFIED_COMPLETED / VERIFIED_LOAN / VERIFIED_FREE_TRANSFER
任意状态 → CANCELLED / UNKNOWN / REVIEW_REQUIRED
```

- 非法转换直接抛 `InvalidTransition`；
- **禁止** `OBSERVED → VERIFIED_COMPLETED`、`AGREED → VERIFIED_COMPLETED` 以外的跳级；
- 球员俱乐部变化只能进入 `CANDIDATE`，不能直接确认完成。

## 每次转换保存

- 事件时间（`game_date`）；
- 数据来源（`source`）；
- 原始证据（`evidence_json`）；
- 变更前/后状态（`previous_state` / `verification_status`）；
- 可信度（`confidence`）；
- 是否可进入学习（`learning_eligible`）。

只有 `VERIFIED_COMPLETED / VERIFIED_LOAN / VERIFIED_FREE_TRANSFER` 的 `learning_eligible=True`。

## 幂等与去重

`TransferLearningEvent.event_key` 由「球员/事件类型/前后状态/日期/金额/来源」确定性哈希生成；
唯一约束兜底重复扫描、页面重复加载、重启与存档切换。

## 监控范围

优先复用现有能力：

- `transfer_learning.process_incremental`（增量事件）；
- `transfer_opportunities` / `TransferOpportunityEvent`（挂牌、租借挂牌、合同到期）；
- `transfer_negotiations` / `NegotiationEvent`（已知谈判）。

本版本没有新增平行监控系统。

## 存档隔离

- 所有事件带 `fm_save_id`；
- 存档切换时旧任务由 `background_scan` 的同存档锁与检查点隔离；
- A→B→A 验证见 `tests/test_v440_market_learning.py::test_save_isolation` 与既有 V4.3.7 A/B/A 证据。

## 真实能力边界

- 如果 Deal Table 仍 `LAYOUT_UNSUPPORTED`，未来交易只能来自导入/用户确认；
- 不伪造谈判过程；无法读取时保持 UNKNOWN。
