# V4.5.7 发布检查清单

- 基线：`6dbec2a`（V4.5.6）
- 分支：`feature/v4.5.7-release-hardening`
- 目标：发布候选（RC），不合并 main、不创建正式 Release
- 更新日期：2026-12-04

## 一、代码与数据

| 检查项 | 状态 | 证据 |
| --- | --- | --- |
| P0：覆盖率/账本接口路径安全 | PASS（11 项测试） | `test_v457_path_security.py` |
| 客户端不能再传任意 `save_path` | PASS | `routes_intelligence.py`、`routes_transfer_ledger.py` |
| 符号链接/穿越/目录越界/身份不匹配 | PASS | `save_path_guard.py` |
| 货币默认跟随 FM27 | PASS（18 项测试） | `test_v457_currency_mode.py` |
| 旧 `source=user` 不阻止自动同步 | PASS | `test_follow_mode_overrides_legacy_user_source` |
| 独立显示模式不被覆盖 | PASS | `test_independent_display_choice_is_not_overridden` |
| 设置页构建号由后端自动获取 | PASS | `test_fm27_preferences_uses_active_save_build` |
| 货币索引 0/7 真实校准 | PASS | `CURRENCY_ACCEPTANCE.md` |
| 多存档货币隔离 | PASS | 18 项测试 + 旧测试 |
| 原始金额/币种/汇率不被改写 | PASS | `test_original_transfer_amount_unchanged` |
| 真实存档只读 | PASS | 解析日志、安装验收 |
| 逐层覆盖率解释 + 互斥口径 | PASS | `TRANSFER_COVERAGE.md` |
| 买断/工资承担/回购 | `NO_EVIDENCE` | `TRANSFER_TERMS.md` |
| 条款触发/实际付款 | `NOT_AVAILABLE` | 同上 |
| AI 学习去重与门禁 | PASS | `AI_LEARNING_AUDIT.md` |
| 后台生命周期状态机 | PASS（单测） | `BACKGROUND_STABILITY.md` |

## 二、构建与测试

| 检查项 | 状态 | 证据 |
| --- | --- | --- |
| 本地全量后端测试 | PASS（1,298 passed / 4 skipped / 0 failed） | `TEST_REPORT.md` |
| 前端类型检查 + 构建 | PASS | `vue-tsc` + `vite build` |
| .NET 解决方案构建 | PASS | `dotnet build` |
| LiveReader / Agent 发布 | PASS | `publish/win-x64` |
| 数据库迁移往返 | PASS | `DATABASE_MIGRATION.md` |
| 真实数据升级（副本） | PASS（11,779 条） | `DATABASE_MIGRATION.md` |
| 安装包构建 | PASS | `PACKAGE_MANIFEST.md` |
| GitHub Actions 7 Job | 见 PR #61 最新 run | — |
| Playwright（CI） | 见 PR #61 最新 run | — |

## 三、安装与安全

| 检查项 | 状态 | 证据 |
| --- | --- | --- |
| Windows 全新安装 | PASS（本机实测） | `INSTALLATION_TEST.md` |
| 冷启动（两次） | PASS | 同上 |
| 数据库初始化 | PASS | 同上 |
| 同版本覆盖安装 | PARTIALLY_VERIFIED | 同上 |
| V4.5.6→V4.5.7 安装器升级 | NOT_RUN | 缺旧安装器 |
| 卸载且保留用户数据 | PASS | 同上 |
| Python 依赖 CVE | PASS（0） | `SECURITY_AUDIT.md` |
| .NET 依赖漏洞 | PASS（0） | 同上 |
| npm 依赖审计 | PASS（1 MEDIUM，ACCEPTED_RISK） | 同上 |
| 1 小时稳定性 | 见 `BACKGROUND_STABILITY.md` | — |
| 4/8 小时稳定性 | NOT_RUN | — |

## 四、文档

| 文档 | 状态 |
| --- | --- |
| RELEASE_CHECKLIST.md | 本文件 |
| FINAL_ACCEPTANCE.md | 完成 |
| CURRENCY_ACCEPTANCE.md | 完成 |
| TRANSFER_COVERAGE.md | 完成 |
| TRANSFER_TERMS.md | 完成 |
| AI_LEARNING_AUDIT.md | 完成 |
| BACKGROUND_STABILITY.md | 完成 |
| PERFORMANCE.md | 完成 |
| DATABASE_MIGRATION.md | 完成 |
| SECURITY_AUDIT.md | 完成 |
| INSTALLATION_TEST.md | 完成 |
| PACKAGE_MANIFEST.md | 完成 |
| KNOWN_LIMITATIONS.md | 完成 |
| TEST_REPORT.md | 完成 |
| RELEASE_NOTES.md | 完成 |

## 五、发布纪律

| 规则 | 遵守 |
| --- | --- |
| 不直接推 main | 是（仅 feature 分支 + PR） |
| 不擅自合并 PR | 是（PR 保持 Draft/待审查） |
| 不创建正式 GitHub Release | 是 |
| 不删除测试 | 是（仅按新规格更新旧断言） |
| 不降低 CI 门槛 | 是 |
| 不伪造数据/不把模拟当真实 | 是 |
| 未执行测试不标记通过 | 是（4h/8h、安装器升级标记 NOT_RUN） |
| 不在游戏运行时写存档 | 是（只读） |
