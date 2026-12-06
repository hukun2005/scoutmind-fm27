# V6.3 AI 学习验证

## 学习准入（沿用并强化）

只有同时满足以下条件的交易进入已完成金额学习：

- `verification_status = VERIFIED`
- `status = completed`
- `record_kind ∈ {PERMANENT, LOAN}`
- 金额已知（`base_fee` 非 NULL），币种可用

注册变更（`fm27_club_join`）与未完成报价一律 `learning_eligible=False`，不参与金额学习。

## 原始证据可追溯

每条原始观测保留 `source_record_id`、`raw_payload_json`、`raw_payload_hash`，
学习事件可回溯到原始交易行，满足“样本可追溯”要求。

## 真实存档样本

布莱顿 3,171 条、埃弗顿 11,706 条已完成交易为当前窗口的金额学习样本基数
（实际进入学习的条数取决于金额/币种可用性，由既有 `TransferClauseLearningEngine` 判定）。

## 不做的

- 不用注册变更学习金额；
- 不用待处理报价学习成交价；
- 未知金额不按 0 学习；
- 未知币种不参与金额倍数计算；
- 不用外部现实转会价补齐。

## 状态

当前窗口真实交易学习：PASS（沿用既有引擎）。
历史已结束窗口逐笔金额学习：`BLOCKED_BY_SOURCE`（无数据，不伪装）。
