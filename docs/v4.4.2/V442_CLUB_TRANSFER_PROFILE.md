# V4.4.2 俱乐部交易画像

## 原则

- 买方、卖方、租借**分开学习**，不混合计算；
- 只使用真实已完成交易；预测、未验证、`synthetic` 不进入；
- 按存档隔离；
- 时间衰减：半衰期 2 年，越久远权重越低；
- 样本不足只给保守描述，不断言“一定会接受”。

## 实现

`app/services/club_profiles.py`

- `rebuild_profiles(session, save_id, club_ids=None)`
- `get_profile(session, save_id, club_id)`

写入既有 `club_transfer_profiles.stats_json / confidence_json`，不新建重复表。

### buyer_profile / seller_profile

| 指标 | 说明 |
|---|---|
| `deals` | 永久转会笔数（租借单独统计） |
| `priced_deals` | 有金额笔数 |
| `weighted_mean_fee` | 时间衰减加权均价 |
| `median_fee / min / max` | 原始金额中位数与区间 |
| `median_age` | 年龄中位数 |
| `position_mix` | 位置分布 |
| `clause_mix` | 条款类型分布 |
| `installment_tendency` | 分期条款占比 |
| `addon_tendency` | 附加奖金占比 |
| `sell_on_tendency` | 二转分成占比 |
| `currency_mix` | 币种分布 |

### loan_buyer_profile / loan_seller_profile

租借笔数、租借占比、有租借费/工资承担的样本数与中位数。

## 置信度

- ≥20 笔：high；
- ≥8 笔：medium；
- >0：low；
- 0：none / `INSUFFICIENT_SAMPLE`。

## API

- `POST /api/v1/market/profiles/rebuild`
- `GET /api/v1/market/clubs/{club_id}/profile`
- Agent 工具：`get_club_transfer_profile`

## 测试

`test_club_profile_separates_buyer_seller_and_loans`：买方 1 笔永久、卖方 0 笔、租借 1 笔，互不混淆。
