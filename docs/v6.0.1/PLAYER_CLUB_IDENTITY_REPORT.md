# V6.0.1 球员身份与俱乐部绑定报告

- 验收时间：2026-12-06（本地）
- 真实存档：`hu kun-布莱顿.fm`（只读快照）
- 状态口径：PASS / PARTIAL / FAIL / BLOCKED / NOT_RUN

## 1. 根因

真实账本路径 `transfer_man → LedgerRecord → TransferLedgerRepository` 只登记了球员 UID 与姓名：

- `SaveIdentityResolver` 早就提供 `player_current_club_uid()`（读取存档 `players.club_uid`），
- 但 `LedgerRecord` 没有携带该字段，`_ensure_player_instance()` 创建 `PlayerInstance` 时 `club_id` 永远为 NULL，
- 账本同步也没有调用既有的俱乐部关联服务。

因此 `transfer_learning.learning_adjustment()` 只能返回：

```
"球员当前俱乐部未知，无法使用俱乐部画像"
```

这不是画像算法问题，而是真实字段在中间层被丢弃。

## 2. 修复

| 改动 | 说明 |
| --- | --- |
| `LedgerRecord` 新增 `player_current_club_uid/name/nation_id` | 只来自存档 `players.club_uid`，缺失为 `None` |
| 提取器写入当前俱乐部 | `extract_from_save()` 每条记录读取一次解析器 |
| `TransferLedgerRepository._bind_current_club()` | 仅补空值或修复悬空/跨存档引用；不覆盖本存档已验证关联；无 uid 保持 NULL |
| 来源标记 | `player_club_field`（与既有导入器一致），`club_linked_at` 同步写入 |
| 安全边界 | 不使用姓名模糊匹配；买方/卖方 club 仍只由 `team_id → club_uid` 解析；所有引用校验 `fm_save_id` |
| 统计 | 同步结果新增 `identity_club_bound` |

## 3. 真实存档验收（布莱顿，27.1.1+2511875，schema 36）

临时 SQLite（`%TEMP%\v601_brighton.sqlite3`），不触碰用户数据库：

| 指标 | 数值 | 状态 |
| --- | ---: | --- |
| transfer_man 声明行 | 1,732 | PASS |
| 行边界解析 | 586 | PASS |
| 入库交易 | 39（全部 status=19 PENDING） | PASS |
| 含当前俱乐部 uid 的记录 | 39 / 39 | PASS |
| 新建 PlayerInstance | 39 | PASS |
| `club_id` 已绑定 | 39 / 39 | PASS |
| `club_id` 为 NULL | 0 | PASS |
| 关联来源 | `player_club_field` 39 | PASS |
| 跨存档球员俱乐部引用 | 0 | PASS |
| 跨存档买方俱乐部引用 | 0 | PASS |
| 跨存档卖方俱乐部引用 | 0 | PASS |

样本（未来预签约）验证了语义正确性：例如 Cavan Sullivan 2028-01-01 转会曼城，存档当前俱乐部仍是卖方费城联合——绑定的是“当前俱乐部”，不是盲目取买方。

## 4. 回归测试

`backend/tests/test_v453r1_transfer_ledger.py` 新增 4 项：

1. 永久转会：`PlayerInstance.club_id` = 存档当前俱乐部，买方/卖方 `from/to_club_id` 同存档；
2. 当前俱乐部既非买方也非卖方时，按存档字段绑定，不猜测；
3. 缺当前俱乐部时保持 NULL；已验证关联不被覆盖；
4. 租借与自由转会：都绑定可验证当前俱乐部；自由转会无卖方时 `from_club_id` 保持 NULL。

结果：该文件 18 项全部 PASS。

## 5. 大规模回归（埃弗顿副本）

用新代码在 `v601_night.sqlite3` 副本上重新同步（源快照只读）：

| 指标 | 修复前 | 修复后 |
| --- | ---: | ---: |
| PlayerInstance | 10,705 | 10,705 |
| `club_id` 已绑定 | 0 | **10,691** |
| `club_id` 为 NULL | 10,705 | 14（存档本身无当前俱乐部） |
| 跨存档错误绑定 | 0 | 0 |
| 关联来源 | — | `player_club_field` 10,691 |

同步统计：`identity_linked=10,732`，`identity_club_bound=10,691`，`identity_collisions=0`，`duplicate_source_ids=0`。

## 6. 仍存在的限制

- 布莱顿只有 39 条 PENDING、0 条已完成，无法在该存档验证“历史成交学习样本参与计算”；见 `AI_RECOMMENDATION_FINAL_REPORT.md`。
- 埃弗顿 14 条 NULL 是存档未提供当前俱乐部，不是关联失败；保持 NULL 是正确行为。
- 旧存档的绑定回填需要一次账本重新同步；本次在副本上执行，未改写历史原始证据，也未覆盖用户数据库。

## 6. 结论

- `PlayerInstance.club_id` 绑定根因已修复，真实账本路径 **PASS**（本存档 39/39，错误关联 0）。
- 不覆盖、不猜测、跨存档隔离：**PASS**。
