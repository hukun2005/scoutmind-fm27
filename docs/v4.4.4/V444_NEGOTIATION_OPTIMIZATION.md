# V4.4.4 AI 交易方案优化

## 目标

在已选目标球员上，结合历史成交、俱乐部卖方画像、合同、身价与预算，生成可比较的报价结构。

## 方案类型

`app/services/proposal_optimizer.py`

| 类型 | 说明 |
|---|---|
| PERMANENT | 普通永久转会，首付=固定费用 |
| INSTALLMENTS | 分期付款，首付 50%，确定未来 50% |
| FEE_PLUS_ADDONS | 固定费用 90% + 条件奖金 15% |
| LOAN_WITH_OPTION | 租借（首付约 10%）+ 潜在买断 |
| LOAN_WITH_OBLIGATION | 租借 + 强制买断，买断额为确定未来支出 |

比例是基于历史条款习惯的**推断起点**，不是游戏内真实报价；`confidence=INFERRED`。

## 比较维度

每个方案分别展示：

- 首付款；
- 固定转会费；
- 分期金额；
- 确定未来支出；
- 条件性奖金；
- 潜在附加费用；
- 工资成本；
- 预算压力；
- 历史经验支持程度（NONE / LOW / MEDIUM / HIGH）；
- 谈判难度（定性）；
- 主要风险。

## 不作假

- 不输出“接受概率”数值；
- 样本不足时只用定性描述；
- 没有价格证据时不生成方案（`proposals=[]`），绝不编造金额；
- 不自动报价、不自动接受/拒绝、不写 FM27 内存或存档。

## 数据来源

- 价格：优先同位置历史成交中位价，其次球员身价（标注 ESTIMATED）；
- 俱乐部画像：`club_profiles.get_profile`（买方/卖方/租借分开）；
- 预算：`budget_affordability` 四桶模型。

## API 与工具

- `POST /api/v1/transfers/{instance_id}/proposals`
- Agent 工具：`compare_transfer_structures`、`get_transfer_learning_evidence`

## 测试

`test_proposals_need_price_evidence_and_feedback_is_recorded`：无价格证据时不生成方案。
