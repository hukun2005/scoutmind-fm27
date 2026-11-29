# V4.2.2 统一游戏时间（SaveGameClock）报告

> 代码：`backend/app/services/game_clock.py`（新增）
> 测试：`backend/tests/test_v422_game_clock.py`（7 个场景）
> 关联：`docs/v4.2.1/BASELINE-REPORT.md` 第 4 节

## 1. 问题

V4.2.1 基线盘点发现，仓库没有任何统一的游戏日期来源，至少 9 处业务计算在拿不到快照日期时
**静默回退到电脑系统日期**：

| 位置 | 原实现 | 影响 |
|---|---|---|
| `analytics/squad.py` | 最新快照日期，否则 `date.today()` | 合同到期分桶 |
| `services/transfer_radar.py` | 独立重复实现同一逻辑 | 引援雷达合同/年龄 |
| `analytics/recruitment.py` | `_months_until` 直接用 `date.today()` | 合同到期引援建议 |
| `analytics/transfers.py` | 无快照时 `date.today()` | 目标球员年龄 |
| `services/transfer_strategy.py` | `snapshot.game_date or date.today()` | 合同策略 |
| `services/transfer_director.py`（2 处） | `date.today()` / `date.today()-30d` | 合同风险、近期转会 |
| `ingestion/importer.py` | 无 `game_date` 时用 `utcnow().date()` 推导年龄 | 导入数据失真 |
| `analytics/deals.py` | 公开 `today()` 助手（未被使用） | 误用风险 |

后果：A/B 存档切换、游戏日期早于/晚于电脑日期时，合同剩余月数、年龄、近期转会统计会随
电脑时间漂移，且响应里无法识别是否 fallback。

## 2. 设计

新增 `game_clock.resolve(session, save_id) -> GameClock`：

```python
@dataclass(frozen=True)
class GameClock:
    save_id: int
    game_date: date | None
    source: str            # snapshot | capture_run | system_clock_fallback
    confidence: str        # high | none
    save_identity: str     # "{save_id}:{game_build}"
    is_fallback: bool
    observed_at: datetime | None
```

### 时间优先级

1. **`snapshot`**：当前存档快照上报的 `max(game_date)`——Reader 从存档读到的游戏日期，
   `confidence="high"`。
2. **`capture_run`**：仅当快照没有游戏日期时，取本存档最新一条可信捕获记录
   （`status ∈ succeeded/partial/completed/done`）的 `game_date`。
3. **`system_clock_fallback`**：两者都没有，`is_fallback=True`、`confidence="none"`，
   并在 `payload()["warning"]` 中明确告警。

### 明确不做的事

- 不把 `observed_at`（现实采集时间）当游戏日期。
- 不缓存：一次聚合查询即可，导入/切换存档后立即生效，避免“旧存档时间覆盖新存档”。
- 不在无法确定时猜 0 或猜日期：`importer._age` 在缺少游戏日期时返回 `None`（未知保持 NULL）。

### 存档隔离

- 所有查询都按 `PlayerInstance.fm_save_id == save_id` 或 `CaptureRun.fm_save_id == save_id` 限定；
- `save_identity = "{save_id}:{game_build}"`，便于调用方在存档身份变化时丢弃本地状态；
- 无进程级/跨请求缓存，因此不存在跨存档污染。

## 3. 改造清单

| 文件 | 改动 |
|---|---|
| `app/services/game_clock.py` | 新增统一时钟 |
| `app/analytics/squad.py` | `_reference_date` 委托 `game_clock.reference_date` |
| `app/services/transfer_radar.py` | 删除重复实现，委托时钟 |
| `app/analytics/recruitment.py` | `_score_candidate` / `_risks` / `_apply_rule` / `_months_until` 接收 `reference`；3 个入口按存档解析一次 |
| `app/analytics/transfers.py` | 无快照时使用存档时钟 |
| `app/services/transfer_strategy.py` | 合同基准日使用存档时钟 |
| `app/services/transfer_director.py` | 合同剩余、近 30 天转会窗口使用存档时钟 |
| `app/ingestion/importer.py` | 无游戏日期时年龄返回 `None`，不再用系统日期推导 |
| `app/analytics/deals.py` | 删除未使用的 `today()` 助手，消除误用入口 |
| `app/services/user_experience.py` | `data-health` 的 `game_date` 由时钟填充，并新增 `save.game_clock` 元数据 |

`simulator.generated_at` 保留 `date.today()`：它是“模拟运行时间戳”，不是业务参考日期，
报告中单独说明，未混入游戏时间。

## 4. 接口

`GET /api/v1/system/data-health` 的 `save` 现在返回：

```json
{
  "id": 2,
  "name": "真实数据样本",
  "game_date": "2026-07-14",
  "game_clock": {
    "save_id": 2,
    "save_identity": "2:26577676",
    "game_date": "2026-07-14",
    "source": "snapshot",
    "confidence": "high",
    "is_fallback": false,
    "observed_at": "2026-11-20T09:41:00",
    "warning": null
  }
}
```

原有 `game_date` 字段保留（以前恒为 `null`），本次改为真实值，属于向后兼容的填充。

## 5. 测试

`backend/tests/test_v422_game_clock.py`（全部 PASS）：

| 场景 | 断言 |
|---|---|
| 游戏日期早于电脑日期（2020-01-15） | 返回 2020-01-15，`is_fallback=False` |
| 游戏日期晚于电脑日期（+400 天） | 返回未来日期，不回落 |
| 游戏日期缺失 | `source=system_clock_fallback`，`is_fallback=True`，`warning` 非空 |
| 有 `observed_at` 但无 `game_date` | 不得把 2026-11-20 当游戏日期 |
| A/B 存档隔离 + A/B/A 切换 | A=2026-07-14，B=2027-01-05，切回 A 仍为 2026-07-14 |
| 新游戏日期导入 | 立即读到新日期（无陈旧缓存） |
| 快照无日期 + 可信 capture_run | 使用 capture_run 的 2026-09-01，`source=capture_run` |

相关回归：`test_sm029_recruitment_performance.py`（查询预算）、
`test_v332_05_transfer_director.py`、`test_transfer_radar_batch.py`、`test_sm005_transfer_perf.py`
全部通过，未降低任何查询预算断言。

## 6. 已知限制

1. 真实存档 2 的 4 次导入都上报 `game_date=2026-07-14`。无法从数据层判断是“游戏内日期确实
   没推进”还是“Reader 日期来源未跟随”，后者需要真实 FM27 会话验证（`BLOCKED_PENDING_REAL_FM27`）。
2. `simulator.generated_at` 仍为现实运行时间戳（语义不同，不参与业务判断）。
3. 游戏日期较旧时，合同剩余月数可能出现负数（已过期）；这是真实事实，未做截断。
