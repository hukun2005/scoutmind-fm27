# V4.2.2 历史快照链路审计报告

> 审计对象：真实只读副本 `%TEMP%\sm-v4-05\real.db`（存档 2「真实数据样本 FMSuperScout 2026-07-14」，54,570 名球员）
> 工具：`scripts/audit_v422_history_pipeline.py`（默认只读）、`GET /api/v1/data-quality/history-pipeline`
> 代码：`backend/app/analytics/history_pipeline.py`（新增）

## 1. 结论先行

**“148,070 条历史快照 → 0 名可分析球员”不是计算 bug，而是数据口径导致的必然结果：**

> 该存档的全部 148,070 条快照都上报同一个游戏日期 `2026-07-14`。
> 同一游戏日的重复扫描只算 **一个** 观测点，因此没有任何球员拥有 2 个以上有效观测点，
> 成长分析为 0 是**正确**的。

V4.2.2 修复的是三件事：

1. **链路可追踪**：新增逐层计数接口与脚本，不再只输出最终 0。
2. **口径漏洞**：修复“未跑 canonical 时，同一游戏日的多次扫描被当成多个成长点”的 legacy 路径缺陷。
3. **可解释性**：发展榜单为空时返回 `empty_reason`，前端直接展示真实原因。

## 2. 逐层计数（存档 2）

| 层级 | 数量 | 说明 |
|---|---:|---|
| 原始快照 | 148,070 | 4 次导入：1 次 FMSuperScout（1,500）+ 3 次 FM27 Live Reader |
| 带 `game_date` 的快照 | 148,070 | 100% 覆盖 |
| 无 `game_date` 的快照 | 0 | — |
| **不同游戏日期** | **1**（2026-07-14） | 关键瓶颈 |
| 不同现实采集日 | 3（11-18 / 11-19 / 11-20） | 现实时间，**不能**当游戏时间 |
| 有快照的球员 | 54,570 | — |
| ≥2 条原始快照的球员 | 48,089 | 之前报告中的 48,089 |
| **≥2 个不同游戏日期的球员** | **0** | 直接决定成长分析 |
| canonical 行 | 54,570 | 每人 1 行 |
| canonical `resolved` / `needs_review` | 10,669 / 43,901 | 同日冲突需人工确认 |
| ≥2 个 canonical 观测点的球员 | 0 | — |
| legacy 回退可分析球员 | 0 | — |
| **最终可分析球员** | **0** | 口径正确 |

### 排除原因分桶

| 原因 | 球员数 |
|---|---:|
| `single_game_date_only`（有 ≥2 次快照但都落在同一游戏日） | 48,089 |
| `multi_game_date_but_no_usable_canonical` | 0 |
| `never_had_two_snapshots`（只有 1 次快照） | 6,481 |
| 合计 | 54,570 |

## 3. 规范化规则审查

| 检查项 | 结论 |
|---|---|
| `player_id` / canonical identity 映射 | 一人一实例，54,570 实例对应 54,570 canonical 行，无错并 |
| `save_id` 隔离 | 所有查询按 `fm_save_id` 限定；存档 1/2 数据不交叉 |
| `snapshot_date` | 直接取快照 `game_date`；缺失时才用 `observed_at.date()` 作为**最后手段**，本存档无此情况 |
| `observed_at` | 现实采集时间，审计中单列，不参与游戏时间线 |
| 重复快照 | 同日同球员 148,070 → 54,570 组，**合并 93,500 条同日重复**（原始快照保留，不删除） |
| 导入顺序 | 4 次导入按 `observed_at` 串联，canonical 取同日最后一条为 `canonical_snapshot_id` |
| 时间线冲突 | 43,901 组 exists 冲突：主要来自不同 Reader 版本/数据源与能力值变化，进入 `needs_review`，不自动采信 |
| 不同存档混合 | 无；存档 1（演示）4 个游戏日期、92 名可分析球员，与存档 2 完全分离 |

### canonical 复算 dry-run（幂等验证）

```
groups=54,570  resolved=10,669  needs_review=43,901  duplicate_rows=93,500  written=0 (dry-run)
```

- 复算分组数与现有 canonical 行数完全一致（54,570），**可重复执行、不会产生重复结果**；
- 冲突类型（同日多源对比）：`ability_changed` 43,771、`mixed_changes` 33,694、`valuation_changed` 28,554、
  `contract_changed` 8,771、`physical_data_changed` 8,944 等；
- 冲突样本全部是**同一游戏日的不同来源/版本差异**，不是跨日成长；
- 因此“降低可信度门槛以凑出成长人数”在本存档没有任何合理依据，未执行。

## 4. 修复内容

| 问题 | 修复 | 位置 |
|---|---|---|
| 榜单为空时只返回 `total=0` | 空状态返回 `empty_reason{code,message}` + `pipeline` 逐层计数；前端发展页直接展示原因 | `analytics/development.py`、`views/DevelopmentView.vue` |
| 未跑 canonical 时，同日多次扫描被当成多个成长点（虚假成长） | legacy 回退路径按 `game_date` 去重，并要求 ≥2 个不同日期；时间线按日期取最后一条 | `analytics/development.py`、`analytics/canonical.py` |
| 审计不可复用 | 新增只读审计 API 与 CLI（`--json` / `--dry-run-canonicals` / `--apply-canonicals`） | `api/routes_quality.py`、`scripts/audit_v422_history_pipeline.py` |
| 排除原因不可见 | `excluded` 分桶（同上表） | `analytics/history_pipeline.py` |

### 未做的事（有意为之）

- 未删除任何原始快照；
- 未把 `observed_at` 补成 `game_date`；
- 未把 `needs_review` 强行 `resolved` 以抬高人数；
- 未对用户数据库执行 `--apply-canonicals`（只在只读副本上 dry-run）。

## 5. 可恢复重处理（后续需要时）

```bash
# 1) 只读审计
python scripts/audit_v422_history_pipeline.py --database <db> --save-id 2

# 2) 预览 canonical 复算影响（不写入）
python scripts/audit_v422_history_pipeline.py --database <db> --save-id 2 --dry-run-canonicals

# 3) 显式复算（幂等，可中断重跑；不删原始快照，不覆盖人工决策）
python scripts/audit_v422_history_pipeline.py --database <copy-of-db> --save-id 2 --apply-canonicals
```

## 6. 待真实环境确认

真实存档 4 次导入都上报 `2026-07-14`，需用真实 FM27 会话确认游戏内日期是否真的没有推进，
以区分“数据限制”与“Reader 日期来源缺陷”——见 `V4.2.3/FM27-REAL-DATA-ACCEPTANCE.md`，
当前标记 `BLOCKED_PENDING_REAL_FM27`。
