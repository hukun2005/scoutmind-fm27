# V4.5.7 发布检查清单

- 基线：`6dbec2a`（V4.5.6）
- 分支：`feature/v4.5.7-release-hardening`
- 目标：发布候选（RC），不合并 main、不创建正式 Release

## 一、代码与数据

| 检查项 | 状态 | 证据 |
| --- | --- | --- |
| 货币索引 0/7 真实校准 | PASS | `CURRENCY_ACCEPTANCE.md` |
| 游戏内切换自动同步全局显示 | PASS（单测） | `test_v457_release_hardening.py` |
| 用户显式币种不被覆盖 | PASS | 同上 |
| 多存档货币隔离 | PASS | 同上 |
| 原始金额/币种/汇率不被改写 | PASS（代码审查） | `engine.sync_display_currency_from_save` 只改展示设置 |
| 真实存档只读 | PASS | `fm27_local_check.py`、解析日志 |
| 逐层覆盖率解释 | PASS | `TRANSFER_COVERAGE.md` |
| 买断/工资承担/回购 | `NO_EVIDENCE` | `TRANSFER_TERMS.md` |
| 条款触发/实际付款 | `NOT_AVAILABLE` | 同上 |
| AI 学习去重与门禁 | PASS | `AI_LEARNING_AUDIT.md` |
| 后台生命周期状态机 | PASS（单测） | `BACKGROUND_STABILITY.md` |

## 二、构建

| 检查项 | 状态 | 证据 |
| --- | --- | --- |
| 后端测试 | PASS（CI Backend 全量） | 见 `TEST_REPORT.md` |
| 前端类型检查 + 构建 | PASS | `vue-tsc --noEmit` + `vite build` 9.73s |
| .NET 解决方案构建 | PASS | `dotnet build ScoutMind.sln -c Release` |
| LiveReader / Agent 发布 | PASS | `publish/win-x64` 两个单文件 exe |
| 数据库迁移往返 | PASS | `DATABASE_MIGRATION.md` |
| 真实数据升级（副本） | PASS | 11,779 条无丢失 |
| 安装包构建 | 进行中 / 见 `INSTALLATION_TEST.md` | NSIS |

## 三、文档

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

## 四、发布纪律

| 规则 | 遵守 |
| --- | --- |
| 不直接推 main | 是（仅 feature 分支 + PR） |
| 不擅自合并 PR | 是（PR 保持 Draft/待审查） |
| 不创建正式 GitHub Release | 是 |
| 不删除测试 | 是 |
| 不降低 CI 门槛 | 是 |
| 不伪造数据/不把模拟当真实 | 是 |
| 未执行测试不标记通过 | 是（长时测试标记 NOT_RUN） |
| 不在游戏运行时写存档 | 是（只读） |
