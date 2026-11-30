# V4.3.4 Phase 5 — 角色评分模型对比报告

## 1. 上游 FMSuperScout 的角色评分

来源：`app/app.js`（`ROLES`、`roleScore`、`metaScore`、`META_W`、`META_GK_W`）。

### 1.1 19 个战术角色

`ROLES` 共 19 项：门将 2（GK、Sweeper Keeper），中卫 2（CD、BPD），边卫 2（FB、WB），防守中场 3（DM、DLP、BWM），中场 3（CM、B2B、AP），边路/前腰 3（Winger、Inside Forward、AM），中锋 4（AF、Poacher、Target Man、Complete Forward）。

每个角色定义：

- `pos`：适用的 FM 位置列表（如 WB 为 `DL/DR/WBL/WBR`）；
- `key`：关键属性（权重 2）；
- `pref`：偏好属性（权重 1）。

```text
roleScore = Σ(attribute × weight) / Σ(weight)，key=2、pref=1，输出 1–20 分
```

缺失属性直接跳过，不按 0 计；角色按球员位置过滤，门将与非门将互斥。

### 1.2 Meta Score（独立于角色）

- 权重来自 FM-Arena 的属性实测（`Pace 20.5`、`Acceleration 20.4`、`JumpingReach 11.6`…），输出 1–20；
- 门将有独立权重（Reflexes 12.8、Agility 8.0、Acceleration 4.7、Pressure 4.1、Pace 3.5、AerialReach 3.4）；
- `metaPaScore` 把同一权重套在“按 PA 投影后的属性”上（`projectAttrs`）。

### 1.3 上游的验证状态

- Meta 权重有公开实测来源（FM-Arena），属于**外部实验权重**；
- 角色 key/pref 划分是作者“按 FM 绿/蓝标记的近似”，**没有声明经过真实比赛回归验证**；
- `metaPaScore` 是潜力投影，不等于真实属性。

## 2. ScoutMind 现有实现

来源：`backend/app/analytics/scoring.py`、`recruitment.py`、`services/transfer_fit.py`。

- 角色模板 8 个（GK、BPD、WB、DM、CM、IF、AF、AM），权重为 0–1 且和为 1，按 `position_group`（GK/DF/MF/FW）过滤；
- 模板版本化存储（`ScoreTemplateVersion`），响应固定返回 `template_version` 与 `algorithm_version=role-score-1`；
- `score_attributes`：只对**实际读到的属性**加权，再按已观测权重重新标定到 0–100，并返回 `coverage`；
- 没有任何属性时 `score=None`（不可评估），**不写 0 分**；
- `best_role_score` 只在 `coverage ≥ 0.5` 的模板里选最佳；
- 引援/适配层另有 `POSITION_TEMPLATES`（ST/AMC/AML/MC/DM/…）与六维球员评分，缺失维度会重新分配权重并标注不可用，不会静默变 0；
- 明确禁止用 CA 高低代替位置适配。

## 3. 对比结论

| 维度 | 上游 | ScoutMind | 判断 |
| --- | --- | --- | --- |
| 角色数量 | 19 个战术角色 | 8 个通用角色模板 | 上游更细；是否需要扩充取决于真实使用场景 |
| 权重结构 | key×2 + pref×1（1–20） | 归一化权重（0–100） | 表达等价，量纲不同 |
| 缺失属性 | 跳过，按剩余属性平均 | 跳过并按已观测权重重标定 + 报告 coverage | ScoutMind 更稳健，避免“只有速度属性也算高分” |
| 无属性 | 返回 null | `score=None` + 不可评估原因 | 一致，均不伪造 0 分 |
| 门将 | 独立角色与独立 meta 权重 | 独立 GK 模板 | 一致 |
| CA/PA 混淆 | `metaPaScore` 用 PA 投影 | 角色分只用当前真实属性 | ScoutMind 口径更严格，不应引入 PA 投影评分 |
| 验证状态 | meta 有外部实测；角色权重无回归证据 | 模板是显式起始模型，待真实数据校准 | 两边都不能宣称“已验证” |
| 可解释性 | 角色分不返回逐属性贡献 | 返回每个属性的权重、值、贡献、覆盖率 | ScoutMind 更强 |

## 4. 本阶段实施的改进

**无代码改动。** 理由：

- ScoutMind 的评分口径（覆盖率重标定、不可评估不写 0、版本化模板、逐属性贡献）已经优于直接复制上游；
- 上游 19 角色权重缺少本项目的回归证据，直接替换会违反“所有评分必须能解释主要属性依据”和“禁止直接复制 19 个评分”的约束；
- 没有真实存档样本，无法验证新权重是否改善排序。

## 5. 有证据才实施的候选改进

1. **扩充角色模板**（如 Poacher、Target Man、BWM、DLP）：新增模板必须同时补回归测试，验证同位置内排序稳定、缺失属性覆盖率门槛生效；不能只加权重不加测试。
2. **Meta 指标作为独立列**：可借鉴 FM-Arena 权重，但只作为与角色适配并列的确定性指标，绝不替代适配分，也不参与 CA/PA 推断。
3. **禁止 metaPa**：PA 投影属性不是真实属性，不引入。
4. **门将独立权重**：现有 GK 模板已独立；如需更细（清道夫门将），按第 1 条走模板 + 测试流程。

## 6. 后续真实数据验证（NOT_RUN）

- 用真实存档抽样 100 名球员，比较现有 8 角色与候选 19 角色的排序相关性（Spearman）；
- 对同位置球员做人工/比赛表现对照，确认扩角色是否带来实际排序改善；
- 在获得上述证据前，维持现有评分体系不变。
