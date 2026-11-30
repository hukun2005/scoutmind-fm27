# V4.3.2 技术债登记

分类：Critical（数据错误/身份错误/安全问题）、High（功能不完整/并发/恢复）、Medium（性能/一致性）、Low（文案/样式/整洁）。

| ID | 级别 | 问题 | 证据 | 影响 | 处理 |
| --- | --- | --- | --- | --- | --- |
| TD-432-01 | Critical | `agent_tasks` 缺少 `context_version / club_id / career_spell_id / data_version`，任务与俱乐部上下文没有硬绑定 | `models.py` L890-L926 | A 俱乐部任务在 B 俱乐部完成后可能成为当前结论 | Phase 1 迁移 + 运行时绑定 + 发布前校验 |
| TD-432-02 | Critical | `finalize_report` 发现俱乐部变更只降置信度，仍写 AiReport/AgentMessage 并 completed | `nodes.py` L886-L958 | 旧俱乐部报告污染当前工作台 | 引入 `stale_context`，不写当前报告 |
| TD-432-03 | High | 无统一 Current Club Context，前端/Agent/诊断各自解析 | `manager_career.py`、`nodes.py`、`routes_squad.py` | 页面之间俱乐部/赛季/数据版本可能不一致 | 新增 `club_context` 服务与 `/context/current` |
| TD-432-04 | High | AI 总监输出无固定九段式结构 | 全仓库搜索无对应文案 | 普通用户无法快速得到结论 | 新增 `director_brief` 服务与 `/director/brief` |
| TD-432-05 | High | 无自动引援需求（Recruitment Needs） | `analytics/recruitment.py` 仅有评分/候选 | 转会页需要用户自己猜位置 | 基于阵容深度/年龄/合同生成需求 |
| TD-432-06 | High | 引援适配评分只有六维，缺 Squad Need / Financial Fit / Availability / Data Confidence | `recruitment.py` L143-L149 | 评分不能回答「是否解决本队问题」与数据可信度 | 新增七维适配层，保留六维原口径 |
| TD-432-07 | High | 无阵容角色分层与整合风险中心 | `analytics/squad.py` 有 depth/contracts，无 role/risk center | 用户难以判断主力和可出售球员 | Phase 4 服务 + 端点 |
| TD-432-08 | High | 可信度词表与任务书 8 状态不一致 | `analytics/trust.py` `TRUST_STATES` | 前后端/报告口径不统一 | 增加 V4.3.2 映射层，保留旧字段 |
| TD-432-09 | High | 无自动修复审计表 | `quality/` 仅规则与 canonical 审核 | 修复不可追溯、可能静默覆盖 | Phase 6 新表 + 窄规则 + 审计 |
| TD-432-10 | Medium | 大表索引未系统审计 | `models.py` 各表 `__table_args__` 分散 | 慢查询风险 | Phase 7 先列现有索引，再补最小必要索引 |
| TD-432-11 | Medium | 前端首页/总监页信息密度与层级不统一 | `DashboardView.vue`、`DirectorView.vue` | 无意义 KPI 与空图表 | Phase 5 信息架构调整 |
| TD-432-12 | Medium | 部分页面直接拼接球员姓名，绕过 `PlayerName` | 多页面 `.vue` | 中文名/原名显示不一致 | 逐步替换为公共组件 |
| TD-432-13 | Low | 部分空态/错误态文案风格不一致 | `views/*.vue` | 体验割裂 | 统一空态组件用法 |
| TD-432-14 | Low | `docs/` 历史报告命名不统一 | `docs/*` | 检索成本 | 新文档统一 `V432_*` 前缀 |

## 本轮不做（需真实环境或业务决策）

- 真实 FM27 经理身份、A→B→A、真实转会写入验证：无真实游戏环境，标记 BLOCKED。
- 伤病/停赛字段：Reader 未提供，继续标记未知。
- 自动执行真实报价/签约/出售：产品规则禁止，AI 只给方案。
- 汇率在线拉取：无可靠免费来源与授权，保留手工/快照口径。
