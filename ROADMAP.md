# ScoutMind FM27 Roadmap

当前版本：**V4.3.1**（2026-11-29）

## 已交付

| 版本 | 主题 | 状态 |
| --- | --- | --- |
| V3.2.9.2 | 首版公开预览稳定性收口 | DONE |
| V4.2 | 智能工作台、状态体系、统一姓名组件 | DONE |
| V4.2.1–V4.2.8 | 真实数据性能、存档时钟、全局货币 | DONE |
| V4.3 | LangGraph AI 总监、专业 Agent、市场知识、阵容诊断、经理任期、决策复盘 | DONE |
| V4.3.1 | 游戏内官方中文名、经理身份状态机、俱乐部切换、内容指纹持续诊断 | PARTIAL（真实 FM27 经理/A-B-A 为 BLOCKED） |

## V4.3.1 状态明细

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| 游戏内简体中文姓名 | PASS（数据）/ NOT_RUN（界面） | 真实游戏数据，覆盖率 41.02% |
| 全局姓名统一与中英搜索 | PASS | `PlayerName` / `playerDisplayName` |
| 经理身份状态机 | PASS（自动化） | 五状态；真实经理名读取 BLOCKED |
| 俱乐部自动切换 | PASS（自动化） | A→B→A、诊断重建、区间隔离 |
| 持续阵容诊断 | PASS（合同/工资/能力/位置/战术） | 伤病字段 PARTIAL |
| AI 总监前端 | PASS（构建） | 浏览器回归 NOT_RUN |

## 下一步

1. 在真实 FM27 中验证经理姓名读取路径（需定位经过验证的内存实体/显示名函数），消除 `BLOCKED`。
2. 完成真实 A→B、B→A 操作验收与截图。
3. 补齐伤病/停赛字段来源后接入诊断指纹。
4. 为 Agent 任务增加 `context_version`，完成旧任务结果发布级强隔离。
5. Playwright 回归与真实界面中文姓名抽查。

## 相关文档

- [V4.3.1 基线审查](docs/v4.3.1/V431_BASELINE_AND_INTEGRATION_AUDIT.md)
- [V4.3.1 PR 整合](docs/v4.3.1/V431_PR_INTEGRATION_REPORT.md)
- [V4.3.1 中文姓名](docs/v4.3.1/V431_CHINESE_PLAYER_NAME_REPORT.md)
- [V4.3.1 经理身份](docs/v4.3.1/V431_MANAGER_IDENTITY_REPORT.md)
- [V4.3.1 俱乐部切换](docs/v4.3.1/V431_CLUB_SWITCH_REPORT.md)
- [V4.3.1 持续诊断](docs/v4.3.1/V431_CONTINUOUS_DIAGNOSTICS_REPORT.md)
- [V4.3.1 AI 总监 UX](docs/v4.3.1/V431_AI_DIRECTOR_UX_REPORT.md)
- [V4.3.1 最终验收](docs/v4.3.1/V431_FINAL_ACCEPTANCE_REPORT.md)
