# V4.5.7 数据库迁移与升级验收

- 迁移 head：`a7c9e1f3b5d7`（唯一 head）
- 新增迁移：`e9d8c7b6a5f4_currency_preference_source.py`、`a7c9e1f3b5d7_currency_display_mode.py`
- 测试日期：2026-12-04

## 一、新增迁移

`currency_display_preferences` 增加两列：

1. `source`（`e9d8c7b6a5f4`）：`default` / `user` / `save_detection`；
2. `mode`（`a7c9e1f3b5d7`）：`follow_fm27`（默认）/ `independent`。

- 两列都带服务器默认值，已有行自动填充；
- 不修改任何既有列、不删除数据、不回填币种；
- 已有显示币种原值保持不变，不会被迁移改写。

## 二、SQLite 全新库往返

命令（backend 目录）：

```powershell
$env:SCOUTMIND_DATABASE_URL="sqlite:///./ci-fresh-v457.db"
python -m alembic upgrade head
python -m alembic downgrade -1
python -m alembic upgrade head
```

结果：PASS。完整迁移链从初始版本到 `a7c9e1f3b5d7` 全部执行成功；
`downgrade -1` 与再次 upgrade 均成功，无报错。

## 三、真实数据升级测试（非破坏性）

对真实本地数据库做**副本**升级，原库未修改：

1. 复制 `backend/data/scoutmind.db`（53,747,712 字节）到临时目录；
2. 原库版本：`d4e5f6a7b8c9`（V4.5.4）；
3. 执行 `alembic upgrade head`，经过：

| 迁移 | 作用 |
| --- | --- |
| `e5f6a7b8c9d0` | 转会类型小写规范化 |
| `a7c3e9f1b2d4` | 无证据自由转会降级为 `free_unverified` |
| `b8d4f0a2c3e5` | 货币索引校准表 |
| `e9d8c7b6a5f4` | 显示币种来源列 |
| `a7c9e1f3b5d7` | 显示币种模式列（默认 follow_fm27） |

升级前后对比：

| 指标 | 升级前 | 升级后 |
| --- | --- | --- |
| 账本总数 | 11,779 | 11,779（无丢失） |
| completed / pending | 11,706 / 73 | 11,706 / 73 |
| 自由转会类型 | `FREE` 8,915 | `free_unverified` 8,915（语义降级） |
| 条款 | 1,232 | 1,232 |
| 学习事件 | 10,659 | 10,659 |
| 已关联身份 | 10,732 | 10,732 |
| 显示币种来源 | 列不存在 | 既有行自动为 `default` |
| 显示币种模式 | 列不存在 | 既有行自动为 `follow_fm27`，显示币种不变 |

额外验证：在 `b8d4f0a2c3e5` 版本插入一条 `GBP` 显示偏好，升级到 head 后
仍为 `GBP`，`source='default'`，原值未被改写。

## 四、PostgreSQL

- CI `postgres-migrations` Job 覆盖 PostgreSQL 16 全链路升级与
  `tests/test_pg_migrations.py`；本轮结果见 `TEST_REPORT.md`。
- 本次新增迁移使用 `batch_alter_table`，SQLite 与 PostgreSQL 均兼容。

## 五、回滚策略

- `mode` 列可安全 downgrade（仅删除模式标记，不影响币种与金额）。
- 正式升级优先向前迁移；不建议用户 downgrade。
- 迁移不删除、不改写任何历史交易、条款、学习事件或原始金额。

## 六、结论

| 项目 | 状态 |
| --- | --- |
| 全新迁移 | PASS |
| 已有真实数据升级 | PASS（副本） |
| downgrade / 再 upgrade | PASS |
| head 一致性 | PASS（单一 head） |
| 数据丢失 | 无 |
| PostgreSQL | 由 CI 验证（见 TEST_REPORT） |
