# V6.0.1 AI 学习验证

## 真实样本端到端

使用真实存档只读快照 `hu kun-埃弗顿.fm`，在临时 SQLite 中执行：

`fmsave 只读打开 → transfer_man 全量解析 → 条款/分期入库 → 证据验证 → 学习准入 → transfer_learning.process_incremental → 窗口初始化`

| 项目 | 结果 |
| --- | ---: |
| 入库交易 | 11,779 |
| 已完成 | 11,706 |
| 学习准入（VERIFIED + completed） | 10,659 |
| 学习事件 | 10,659 |
| 跳过的非准入记录 | 1,120 |
| 更新俱乐部画像 | 13,199 |
| 条款 | 1,916 |
| 分期计划 | 1,078 |
| 含条款交易 | 940 |
| 学习算法版本 | `transfer-learning-1` |

## 可追溯性

抽查学习事件：

```
event_type=TRANSFER_COMPLETED
verification_status=CONFIRMED
learning_eligible=1
evidence_json={
  "transfer_id": 2,
  "source_record_id": "tm-2ac3940fdc4ecc2baa266010",
  "fee_raw": "4896482",
  "status": "completed",
  "transfer_type": "permanent",
  "clubs_known": true
}
```

学习事件可以回溯到具体交易 ID 与原始来源记录，不是“只增加计数”。

## 学习内容

真实样本已覆盖：

- 买方/卖方分离画像（2501 个买方俱乐部、856 个卖方俱乐部有样本）；
- 首付/分期结构：10,659 笔中 400 笔有分期，比例 3.75%；
- 附加条款组合：出场费、国际出场费、分期、二转分成、额外奖金、租借月费；
- 租借与永久转会分开；
- 条款触发/支付结果：存档不提供，保持 `available=false`，没有用预测值填充。

## 与决策链路

现有 `transfer_learning.club_profile`、`list_events`、`learning_adjustment` 与 AI 转会总监/报价优化器已使用同一数据表；本轮未重写引擎，只修复“账本入不了库”的前置阻断。

## 已验证测试

- `test_v454_bidirectional_learning.py`：买卖双方画像分离、关系表；
- `test_v455_global_integrity.py`：全局完整性与多币种；
- `test_v457_release_hardening.py`：发布加固与学习；
- `test_v332_07_learning.py`、`test_v332_08_online_learning.py`：增量学习与在线学习；
- `test_v601_market_closure.py`：真实来源计数与初始化。

## 限制

- 本机没有在游戏界面逐条核对 11,779 笔交易，界面交叉验证为 **NOT_RUN**；
- `fmsave 0.17.0` 对 `27.1.1+2511875` 整体标记为 unverified build，本轮只对 `transfer_man` schema 36 做了本机结构证据登记；其他 reader 不因此视为已验证；
- 存档未提供币种，AI 金额统计保持 `UNKNOWN`，未做汇率换算；
- 条款语义中额外奖金（EXTRA_BONUS）仍是“结构可读、语义未校准”，不作为确定事实。
