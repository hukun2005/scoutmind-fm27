# V4.3.4 Phase 5 — 身价与财务模型对比报告

## 1. 上游 FMSuperScout 的价值体系

来源：`app/app.js`（`estValue`、`VAL_B`、`feeMultiplier`、`feeEstimate`）、`docs/value-model.md`。

上游区分四类数字，且不混用：

1. **内存真实身价**：扫描器直接从内存读取（文档称约 74% 球员有真实值），有真实值时直接展示，`est=false`，并给出 ±15% 展示带；
2. **模型估算身价**：没有真实值时用声望驱动模型补位；
3. **预估要价**：身价 × `feeMultiplier`；
4. **转会兴趣**：纯启发式，明确声明无 ground truth。

### 1.1 估算身价公式（log-linear）

```text
ln(value) = 10.96
          + 0.997 × wSat(worldRep)/1000
          - 0.069 × age
          - 0.041 × youthHeadroom
          + 0.507 × ln(max(2, contractMonths))
wSat(rep) = min(rep, 7500) + 0.30 × max(0, rep - 7500)   // 声望在高位饱和
```

- 不含 CA：作者用真实数据检验后发现 CA 与声望高度共线，加入 CA 会让回归不稳定且中段严重高估；
- `youthHeadroom`：≤21 岁取全部 PA−CA，≤24 岁取一半，更年长取 0；
- 合同 ≤4 个月再乘 0.7；
- 区间：一般 ±35%，≤20 岁 ±50%（青少年身价受 hype 影响，误差最大）。

### 1.2 预估要价（feeMultiplier）

- 出售意愿优先且不叠加：`setForRelease≈0.2`、`listed=1.0`（挂牌价即俱乐部要价）；
- 合同溢价温和封顶（0.6–1.35），`notForSale` 再 ×1.5，总上限 1.7 / 2.2；
- 年龄与 PA 余量做小幅修正；
- 用卖方队内工资排名代理球队地位（前 2 名 ×1.12，后 40% ×0.92）；
- 买方规模差（“big club tax”）：按我的俱乐部与卖方声望差 ×0.88–1.20。

## 2. ScoutMind 现有实现

来源：`backend/app/analytics/valuation.py`、`transfers.py`、`deals.py`、`models.py`。

- **原始身价**：`player_snapshots.market_value` 保存 Reader/导入直接给出的真实身价，缺失保持 NULL，不做估算填充；
- **估值区间** `estimate_value`：基于**已完成可比转会**的费用分位数（p25/median/p75），按合同剩余时间做 0.70/0.85/1.0/1.05 调整；不足最小样本时直接返回 `insufficient_sample=true`，不给数字；
- 可比中位与当前身价按 **60% / 40%** 混合后再给区间，`basis` 明确记录 `market_value`、`median`、`p25`、`p75`、合同因子；
- 输出带 `method`、`algorithm_version=valuation-1`、`confidence`、`warnings`；
- 交易金额口径：只有 `status='completed'` 且类别计入统计的记录进入价格样本；agreed 的金额只保存不统计；未知金额保持 NULL，绝不当 0；
- 保留 `currency`、`currency_original`、`fee_raw` 等原始信息；货币切换只影响显示，不改库内金额。

## 3. 对比

| 维度 | 上游 | ScoutMind |
| --- | --- | --- |
| 目标 | 估算 FM 身价 + 我的俱乐部要价 | 估算“我签下该球员的合理费用区间” |
| 输入 | 声望、年龄、合同、PA 余量 | 真实已完成可比转会、合同、当前身价 |
| 方法 | 固定系数 log-linear 回归（截图+存档校准） | 可比样本分位数 + 合同因子 |
| 样本不足 | 仍给估算（带宽） | `insufficient_sample`，拒绝给数字 |
| 区间 | ±35% / ±50% | p25–p75（含合同调整） |
| 真实/估算标识 | `est` 标志，`~` 前缀 | `method`、`confidence`、`basis`、`warnings` |
| 币种 | 展示层 €/£ 换算 | 保留原始币种与原始金额 |
| 与成交的关系 | 要价独立于历史成交 | 直接以真实成交为证据 |

## 4. 真实金额与估算金额混用检查

结论：**未发现把估算写成事实或把身价写成成交金额的路径**，但有一处需要持续标注：

- `valuation.estimate_value` 允许 40% 权重使用当前 `market_value`（真实游戏身价，不是成交价）。这不是把身价当转会费，而是“当前身价 + 可比成交中位”的混合估计，结果仍标记为 `method=similar_transfers_quantile` 并附 `basis.market_value` 与警告；
- 该结果不会写入 `Transfer`，不会进入成交价格统计；交易统计只读 `status='completed'` 的 `effective_fee`；
- agreed/未来交易金额即使存在也不计入支出；未知金额保持 NULL。

建议（未实施）：若后续需要向下游展示“这条数字是真实读取还是模型估算”，可把现有 `basis/warnings` 提升为统一的 `value_source` 字段；当前 API 已提供判断依据，暂无必须改动的证据。

## 5. 本阶段实施的改动

**无。** 本次不替换 ScoutMind 身价模型、不修改任何权重：没有真实 FM 校准数据，无法证明新权重更准；任务书也明确要求“只有在有真实 FM 游戏数据支持时才允许修改权重”。

## 6. 可借鉴但不直接替换的部分

1. **声望饱和**：若未来需要为“Reader 未读到身价”的球员补一个明确标注的估算值，可采用 `wSat` 思路，但必须与真实值分字段存储（如 `market_value_estimated`），不得覆盖 `market_value`；
2. **合同期与自由身折价**：ScoutMind 已按月份分档，可对齐为连续曲线，但需回归测试证明排序改善；
3. **买方规模差**：上游的“big club tax”有业务合理性，可作为要价提示，但不应进入成交统计；
4. **不引入**：用 PA 投影提升估值精度（会把潜力当能力）、用同一模型同时输出身价与要价而不加区分。

## 7. 后续验证（NOT_RUN）

有真实存档与成交样本后，按年龄段（≤20、21–24、25–28、29+）分别比较：

- 现有可比成交模型与上游声望模型的绝对/相对误差；
- 声望、合同、CA 对价格的边际影响是否符合 FM 实际；
- 估算区间覆盖率（真实值落入区间的比例）。

达到可重复验证标准前，保持现有模型不变。
