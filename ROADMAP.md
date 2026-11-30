# ScoutMind FM27 Roadmap

当前版本：**V4.3.5**（2026-11-30）

## 已交付

| 版本 | 主题 | 状态 |
| --- | --- | --- |
| V3.2.9.2 | 首版公开预览稳定性收口 | DONE |
| V4.2 | 智能工作台、状态体系、统一姓名组件 | DONE |
| V4.2.1–V4.2.8 | 真实数据性能、存档时钟、全局货币 | DONE |
| V4.3 | LangGraph AI 总监、专业 Agent、市场知识、阵容诊断、经理任期、决策复盘 | DONE |
| V4.3.1 | 游戏内官方中文名、经理身份状态机、俱乐部切换、内容指纹持续诊断 | PARTIAL（真实 FM27 经理/A-B-A 为 BLOCKED） |
| V4.3.2 | 统一上下文、任务隔离、九段式总监、转会需求/七维适配/续约、角色与风险中心、可信度 8 状态、索引 | PASS（真实环境验证项见下） |
| V4.3.3 | CI 回归修复、已达成转会接入、可移植中文名词典与中文优先、真实性能实测、发布构建 | PARTIAL（历史转会 BLOCKED；详见 v4.3.3） |
| V4.3.4 | 上游 1.7.4 升级、快照/成长审计、Deal Table 冲突标记、Reader 文件安全、角色与身价模型研究 | PARTIAL（真实存档与性能 NOT_RUN；历史转会 BLOCKED） |
| V4.3.5 | 真实 FM27 存档验证、大存档导入性能（4.5×）、存档版本号落库、Windows 发布就绪 | PARTIAL（Deal Table/存档身份 BLOCKED；查询性能 PASS） |

## V4.3.4 状态明细

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| 上游 FMSuperScout 1.7.4 | PASS | VerifiedMinors + 替换重试；保留 OutDir 补丁 |
| 版本闸门（26620374 / 26577676） | PASS | 前者 verified，后者 candidate 拒绝扫描 |
| 球员快照与成长 | PASS | append-only、latest_snapshot_id、日期回退、存档隔离；新增 4 项测试 |
| Deal Table agreed | PASS（自动化） / NOT_RUN（真实） | 冲突保留并标记；金额 NULL；历史转会 BLOCKED |
| Reader 稳定性 | PASS（自动化） | 并发闸门、超时/取消、原子写入与有限重试 |
| 角色评分 / 身价模型 | PASS（研究） | 只输出对比报告，未改权重 |
| 真实 FM27 / 性能 | NOT_RUN | 无真实存档与游戏进程 |
| Windows 安装包 | PASS（未签名）/ 干净安装 NOT_RUN | 见 v4.3.4 最终报告 |

## V4.3.3 状态明细

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| CA 筛选回归 / 后端报告竞态 | PASS | 新增筛选与中文姓名 Playwright；`final_result_json` 原子落库 |
| 已达成未执行转会导入 | PARTIAL | C# 映射 + 后端 pending 导入；真实含协议样本 NOT_RUN |
| 历史已完成转会 | BLOCKED | 上游只扫 AGREED；存档/运行时无可验证布局 |
| 中文姓名来源 | PASS | 游戏自身数据；工具跨机器可移植 |
| 中文姓名覆盖率 | PARTIAL | save 2 39.36% / save 3 38.54%；缺失回退英文 |
| 全局中文优先 / 默认隐藏英文 | PASS | `PlayerName.showOriginal` 默认关闭 |
| 经理 / 俱乐部身份与上下文隔离 | PASS（自动化） | 真实埃弗顿俱乐部仍 BLOCKED |
| AI 总监 / 转会决策 | PARTIAL | 结构与证据 PASS；LLM 已用智谱 `glm-4-flash` 真实联调通过 |
| 性能（18.6k / 74.5k） | PASS | P50 20–363 ms；10k/30k/100k NOT_RUN |
| Windows 发布构建 | PASS（本机未签名） | 安装/升级/卸载 NOT_RUN |
| PostgreSQL 迁移 | NOT_RUN（本地） | 交由 CI |

## V4.3.2 状态明细

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| 统一 Current Club Context | PASS | `/context/current` |
| Agent 任务上下文隔离 | PASS（自动化） | `stale_context`；三处校验；旧报告不写当前 AiReport |
| 九段式 AI 总监 | PASS | `/director/brief` + 前端工作台 |
| 引援需求 / 七维评分 / 续约方案 | PASS | 预算未知保持 unknown |
| 阵容角色 / 发展 / 风险中心 | PASS | 未知可用性/预算显式 unknown |
| 数据可信度 8 状态 / 修复审计 | PASS | 冲突不自动修复；可回滚 |
| SQLite 迁移升降级 | PASS | 新增 3 个迁移 |
| 真实 FM27 A→B→A / 真实转会 | BLOCKED | 无真实游戏环境 |
| PostgreSQL 16 迁移 | NOT_RUN（本地） | 交由 CI job |
| 三档分辨率人工视觉走查 | NOT_RUN | 无逐像素评审环境 |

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
2. 完成真实 A→B、B→A 操作验收与截图（V4.3.2 已提供 stale 隔离，但仍需真实证据）。
3. 补齐伤病/停赛字段来源后接入诊断指纹与可用性评分。
4. 在 PostgreSQL 16 与 10 万级球员数据上完成迁移/压测（本轮 NOT_RUN）。
5. 完成 1920/1600/1366 三档人工视觉走查与真实界面中文姓名抽查。

## 相关文档

- [V4.3.2 最终发布准备](docs/v4.3.2/V432_FINAL_RELEASE_READINESS_REPORT.md)
- [V4.3.2 架构审计](docs/v4.3.2/V432_ARCHITECTURE_AUDIT.md)
- [V4.3.2 技术债](docs/v4.3.2/V432_TECH_DEBT_REGISTER.md)
- [V4.3.1 基线审查](docs/v4.3.1/V431_BASELINE_AND_INTEGRATION_AUDIT.md)
- [V4.3.1 PR 整合](docs/v4.3.1/V431_PR_INTEGRATION_REPORT.md)
- [V4.3.1 中文姓名](docs/v4.3.1/V431_CHINESE_PLAYER_NAME_REPORT.md)
- [V4.3.1 经理身份](docs/v4.3.1/V431_MANAGER_IDENTITY_REPORT.md)
- [V4.3.1 俱乐部切换](docs/v4.3.1/V431_CLUB_SWITCH_REPORT.md)
- [V4.3.1 持续诊断](docs/v4.3.1/V431_CONTINUOUS_DIAGNOSTICS_REPORT.md)
- [V4.3.1 AI 总监 UX](docs/v4.3.1/V431_AI_DIRECTOR_UX_REPORT.md)
- [V4.3.1 最终验收](docs/v4.3.1/V431_FINAL_ACCEPTANCE_REPORT.md)
