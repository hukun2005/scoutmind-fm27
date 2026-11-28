# V4.2.1 P6 — 回归测试与性能验证

> 所有结果如实记录。没有删除测试、没有降低断言、没有跳过失败用例。

## 1. 前端构建

```
cd frontend
npm run build
```

结果：**PASS**（vue-tsc + Vite，产物 `dist/`，无类型错误）。

## 2. 前端 E2E

```
cd frontend
npx playwright test --workers=1
```

结果：**146 / 146 PASS（2.6m）**。

其中 V4.2 既有 138 个用例全部通过，本次新增 8 个：

| 文件 | 用例 |
| --- | --- |
| `v4.21-stability.spec.ts` | 取消旧请求不显示离线、过期响应不覆盖新筛选、概览失败隔离、离开页面中止请求 |
| `v4.21-trust.spec.ts` | 治理页可信度状态/覆盖率/来源/限制、发展页成长覆盖不足不显示虚假排名 |
| `v4.21-ai.spec.ts` | 分析目标与范围、事实/推断/无法获得分离、推荐球员跳转、提问中的步骤 |

## 3. 后端 pytest

```
cd backend
python -m pytest tests -q
```

结果：**862 passed, 3 skipped, 2 failed（共 867）**。

### 两个失败（预先存在，非本次改动引入）

```
FAILED tests/test_v332_07_migration_roundtrip.py::test_upgrade_downgrade_upgrade_preserves_data
FAILED tests/test_v332_08_migration_roundtrip.py::test_learning_tables_upgrade_downgrade_roundtrip
AssertionError: assert 'c4d5e6f7a8b9' == 'c7d2f8a41b60'
```

- 原因：v3.3.3-02 新增迁移 `c4d5e6f7a8b9_v3_3_3_02_performance_indexes.py` 成为新的 head；两个测试仍把 `HEAD_REVISION` 写死为 `c7d2f8a41b60`。
- `alembic heads` 输出：`c4d5e6f7a8b9 (head)`。
- **已在干净 worktree 上检出 V4.2 基础提交 `67e458a` 复现同样的两个失败**，证明与 V4.2.1 无关。
- 本次没有修改或跳过这两个测试；修复建议是把常量更新为当前 head（一行），但这会改变既有测试，留待用户确认。

## 4. C# 构建

```
dotnet build ScoutMind.sln -c Release
```

结果：**0 个错误，60 个警告，8.18s**。本次没有修改 `live-reader`；构建用于确认只读边界未被破坏。

## 5. 新增测试覆盖（任务书要求）

| 要求 | 覆盖 |
| --- | --- |
| 发展页面大数据分页 | `test_v421_development_board.py::test_large_page_is_bounded_but_total_is_complete`（600 人，limit=25，total=600） |
| 请求取消 | `v4.21-stability.spec.ts` 前两个用例 + 离开页面中止 |
| 存档切换后旧请求隔离 | 后端 `test_save_isolation_never_mixes_counts`；前端 `GovernanceView` 版本守卫与存档 watch（跨存档 E2E 待真实双存档） |
| 缓存失效 | `test_cache_is_invalidated_by_new_snapshot`、`test_canonical_review_action_changes_data_revision` |
| 数据缺失展示 | `test_v421_data_trust.py` 全部 + `v4.21-trust.spec.ts` |
| AI 报告事实与推断隔离 | `v4.21-ai.spec.ts`（标签断言）+ `test_v421_ai_boundary.py`（写工具隔离） |

## 6. 性能验证

真实只读副本（save 2，54,570 人）：

| 指标 | 优化前 | 优化后 |
| --- | --- | --- |
| development/board 函数冷调用 | 1.74–2.04s | 0.136s |
| development/board HTTP 冷调用 | 2.02s | 0.094s |
| development/board HTTP 缓存命中 | 2.02s | 0.005s |

完整验收见 `docs/v4.2.1/acceptance/V4.2.1-ACCEPTANCE-REPORT.md`。

限制：该副本只有单一 `game_date`，榜单 `total=0`，因此「有 48,000 名真实成长球员时的完整计算」仍未验证，验收标记为 BLOCKED_BY_REAL_DATA。

## 7. 环境

| 项 | 值 |
| --- | --- |
| Node / npm | 使用仓库既有 `frontend/node_modules` |
| Python | `FM27-v4-04\.build-venv` |
| 后端 | uvicorn 127.0.0.1:8011，`SCOUTMIND_DATABASE_URL` 指向 `%TEMP%\sm-v4-05\real.db` |
| 前端 dev | Vite 127.0.0.1:5173（Playwright 复用） |
