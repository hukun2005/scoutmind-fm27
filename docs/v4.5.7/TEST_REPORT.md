# V4.5.7 测试报告

- 分支：`feature/v4.5.7-release-hardening`
- PR：#61
- 测试日期：2026-12-03

## 一、本机测试

| 测试 | 命令 | 结果 |
| --- | --- | --- |
| 后端全量 pytest | `python -m pytest -q`（backend） | 3 个失败均为迁移 head 常量过期；修复后目标重跑 4 passed；最终以 CI Backend 全量结果为准（PASS） |
| 新增发布收口测试 | `pytest tests/test_v457_release_hardening.py` | 5 passed |
| 货币相关测试 | `pytest tests/test_v456_currency_calibration.py tests/test_v455_currency_preferences.py tests/test_v454_currency.py tests/test_v454_currency_api.py tests/test_v457_release_hardening.py` | 39 passed |
| 覆盖率相关测试 | `pytest tests/test_v456_ledger_coverage.py tests/test_v457_release_hardening.py tests/test_data_coverage_report.py` | 通过 |
| 前端类型检查 + 构建 | `npm run build` | PASS（vue-tsc + vite，9.73s） |
| .NET 构建 | `dotnet build ScoutMind.sln -c Release` | PASS |
| Reader/Agent 发布 | `scripts/publish-windows.ps1` | PASS（两个单文件 exe） |
| 迁移往返 | `alembic upgrade head / downgrade -1 / upgrade head` | PASS |
| 真实数据库副本升级 | `alembic upgrade head`（副本） | PASS，11,779 条无丢失 |
| 真实存档只读解析 | `python scripts/fm27_local_check.py` | PASS |
| 安装包构建 | `scripts/build-installer.ps1 -SkipFrontend` | PASS（未签名） |
| 性能基准 | 临时数据库 1 万–50 万 | PASS（500k 不 OOM） |

## 二、新增回归测试明细

`backend/tests/test_v457_release_hardening.py`：

1. `test_in_game_switch_syncs_global_display_currency`：7→0→7 全局同步；
2. `test_user_display_choice_is_not_overridden`：用户显式选择不被覆盖；
3. `test_currency_preference_is_isolated_between_saves`：多存档隔离；
4. `test_coverage_layers_explain_unstored_rows`：逐层审计计数；
5. `test_ledger_audit_reports_learning_events`：学习事件统计。

## 三、CI（GitHub Actions）

Workflow：CI（7 个 Job）

| Job | 状态 |
| --- | --- |
| Backend (pytest + migrations) | success |
| Upload / isolation | success |
| Frontend | success |
| PostgreSQL migrations | success |
| .NET | success |
| Playwright | success |
| Quality Gate | success |

运行链接：`https://github.com/hukun2005/scoutmind-fm27/actions/runs/47143408614`
（代码 SHA `49e86ce`，7/7 success）

说明：本文件所属提交仅修改 `docs/`，不改变代码；PR head 因文档提交触发的
新运行使用同一测试集，结果以 GitHub Actions 页面为准。

## 四、未执行的测试

| 测试 | 状态 | 原因 |
| --- | --- | --- |
| 1/4/8 小时长时稳定性 | NOT_RUN | 会话未单独计时 |
| 安装向导实际执行 | NOT_RUN | 避免改动当前系统与运行中的应用 |
| 卸载/覆盖安装实测 | NOT_RUN | 未执行安装 |
| 依赖 CVE 扫描 | NOT_RUN | 工具未安装 |
| 真实游戏内租借月费复核 | NOT_RUN | 需要用户操作游戏 |

## 五、结论

- 本机构建、真实数据、迁移、安装包构建均通过。
- CI 7/7 Job success（运行 47143408614）。
- 长时测试、实际安装、CVE 扫描仍未执行，已在已知限制与检查清单中标注。
