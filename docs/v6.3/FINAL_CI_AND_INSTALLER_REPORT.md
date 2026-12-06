# V6.3 FINAL CI 与安装包报告

日期：2026-12-07
PR：#79 `https://github.com/hukun2005/scoutmind-fm27/pull/79`

## 1. PR #79 CI（提交 b1e89b2，run 47675521881）

结果：**全部通过**。

| 检查 | 结果 |
|---|---|
| .NET readers and agent | PASS (1m5s) |
| Frontend (typecheck + build) | PASS (1m20s) |
| Playwright (governance) | PASS (5m42s) |
| PostgreSQL migration compatibility | PASS (55s) |
| Upload / identity / agent isolation regressions | PASS (3m12s) |
| Backend (pytest + migrations) | PASS |

PR #79 已于 `2026-12-06T18:02:37Z` 合并进 `main`。

## 1.1 PR #80（V6.2 取证整合）

PR #80 将 #78 的历史取证成果整合进已合并 V6.3/V6.4 的 `main`，并解决唯一文档 add/add 冲突。
其 CI 结果以 GitHub Actions 为准。

## 2. 本地测试

- V6.4 前全量后端 pytest：100% 通过，exit 0，0 失败。
- V6.4 后相关子集：
  - `test_v63_raw_transfer_ledger.py`：15 passed
  - 迁移往返 + head 同步：4 passed
  - `test_v62_historical_transfer_sources.py` + V6.3：21 passed
  - `-k "transfer_ledger or registration"`：39 passed
  - `-k passive`：11 passed

说明：V6.4 提交后的全量 CI 以 GitHub Actions 结果为准，不在本地冒充全绿。

## 3. 数据库兼容

- SQLite：迁移 upgrade/downgrade 往返通过。
- PostgreSQL：CI 中 `PostgreSQL migration compatibility` 任务覆盖。
- V6.4 新增迁移为纯新增列，使用 `batch_alter_table` 兼容 SQLite 重建表。

## 4. Windows 安装包

| 项目 | 状态 |
|---|---|
| 全新安装 | 未在当前环境执行 |
| 覆盖升级 / 旧库升级 | 未在当前环境执行 |
| 卸载重装 | 未在当前环境执行 |
| 安装包脚本完整性 | 未修改 `scripts/build-installer.ps1` |

结论：安装包验收为 `NOT_RUN`，不能用其他平台测试替代。
