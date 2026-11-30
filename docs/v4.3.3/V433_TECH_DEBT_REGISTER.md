# V4.3.3 技术债登记

分类：Critical（数据错误/身份错误/安全问题）、High（功能不完整/并发/恢复）、Medium（性能/一致性）、Low（文案/样式/整洁）。  
每条包含：问题、代码位置、当前行为、预期行为、影响、优先级、解决方案、验收标准。

| ID | 级别 | 问题 | 代码位置 | 当前行为 | 预期行为 | 影响 | 解决方案 | 验收标准 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| TD-433-01 | Critical | CI 上 CA 筛选在翻页/排序后丢失，Playwright 红灯 | `frontend/src/views/PlayersView.vue` 数字筛选 `@change`；`frontend/vite.config.ts`；`frontend/playwright.config.ts` | CI 冷启动 Vite 运行时依赖优化触发整页重载，`change` 尚未写入筛选即丢状态；并发 worker 放大时序 | 筛选在翻页/排序/返回第一页/快速修改后都稳定进入请求 | main CI 长期红，回归信号失效 | 数字筛选改 `@input` + 既有防抖；预打包大依赖；Playwright 固定 `workers: 1`；新增回归用例 | 原用例通过 + 3 条新增筛选用例通过 + 全量 Playwright 绿 |
| TD-433-02 | Critical | 任务 `completed` 但 `report=None` | `backend/app/agent_runtime/nodes.py:finalize_report`、`persistence.py:apply_state` | 终止状态先提交，报告后提交，轮询可读到空报告 | 终止状态与报告同一事务原子落库 | CI 后端随机失败；前端可能显示“已完成无内容” | 在 `finalize_report` 两个分支同事务写 `final_result_json` | `test_v333_runtime_api` 全套通过且不再出现 None 报告 |
| TD-433-03 | Critical | 真实历史转会读不到（0 deal-records） | `third_party/FMSuperScout/src/Dumper.cs:ScanAgreedTransfers`；`live-reader/.../UpstreamDumpMapper.cs` | 只导出“已达成未执行”协议，历史转会不进入协议 | 有可靠来源时导入真实历史转会；无来源时标记 BLOCKED 且不伪造 | 转会历史、市场知识、俱乐部画像只能为空或跨存档回退 | 调研上游/存档/运行时三条路径，保留证据；必要时新增只读数据源 | Phase 2 报告给出 VERIFIED/PARTIAL/BLOCKED 与可复核证据 |
| TD-433-04 | High | 中文姓名构建工具硬编码开发者绝对路径 | `tools/build_player_names_zh.py:L30-L36` | 只能在作者机器运行 | 支持 `--fm-install-dir/--user-data-dir/--input/--output/--audit-output/--dry-run`，自动探测常见目录 | 其他用户无法重建词典，覆盖率停留在旧库 41.02% | 参数化 + 路径探测 + 失败不覆盖旧词典 + 覆盖率/冲突/未识别输出 | 在真实 FM27 环境用参数重建成功；审计输出完整 |
| TD-433-05 | High | 新存档库中 CJK 姓名 0 条 | 词典 `backend/app/localization/data/player_names_zh.json.gz` | V4.3.2 两个真实存档都没有中文名 | 重建词典后真实存档有可验证覆盖率 | 前端“中文优先”在这些存档上退化为英文 | 用便携工具对真实安装/存档重建并重新导入/回填 | 真实库统计出非 0 覆盖率，缺失仍回退英文 |
| TD-433-06 | High | 经理身份状态命名与任务书五状态不完全对齐 | `backend/app/services/manager_career.py:L26-L39,L369-L480` | 使用 `VERIFIED/PENDING_CONFIRMATION/CHANGED/UNAVAILABLE/CONFLICT` | 至少可映射 `VERIFIED/OBSERVED/MANUAL_CONFIRMED/CONFLICT/UNKNOWN` | 报告口径不统一，易把“已知但未验证”写成 VERIFIED | 增加映射层/文档口径，不改历史语义 | API/报告中出现一致映射，占位 ID 恒为 UNKNOWN |
| TD-433-07 | High | 筛选状态不落 URL，整页重载丢失 | `frontend/src/views/PlayersView.vue:applyQueryFilters` 只读不写 | 刷新或整页重载后筛选清空 | 设计支持时筛选可从 URL 恢复 | 深链/刷新体验差；也是 TD-433-01 的诱因之一 | 视产品设计决定是否写 URL；至少保证重载后不产生“半状态” | 文档明确支持范围；若有实现则用例覆盖 |
| TD-433-08 | High | 历史转会缺失时 AI 可能给出基于历史的确定性结论 | `backend/app/services/director_brief.py`、`market_knowledge.py` | 空样本已 `not_a_quote=true`，但总监简报的部分措辞需核对 | 无历史数据时只给当前阵容/市场事实与“数据缺失”说明 | 用户误以为有历史依据 | 审查九段式每段证据来源，缺失段落显式标注 | 九段式在空历史存档上不出现确定性历史结论 |
| TD-433-09 | Medium | 可信度 8 状态与旧 7 状态并存 | `backend/app/analytics/trust.py`、`routes_data_quality` | 新旧字段并存，映射分散 | 统一映射且不破坏旧字段 | 前后端口径漂移 | 建立单一映射函数并在 API 输出标注 | 各端点 `state` 取值均在 8 状态集合内 |
| TD-433-10 | Medium | 大表索引与查询未系统压测 | `backend/app/models.py` 各表索引 | 10 万级规模无实测 | 有 1/3/6/10 万规模搜索/筛选/排序/分页实测数据 | 性能问题不可量化 | 编写压测脚本并记录 P50/P95；补最小必要索引 | Phase 8 报告给出真实测量值，未测项标 NOT_RUN |
| TD-433-11 | Medium | 部分页面仍直接拼接球员姓名 | `frontend/src/views/*.vue` | 中文/英文显示规则可能不一致 | 全部走 `PlayerName`/`playerDisplayName` | 同一球员跨页名称不一致 | 逐页替换并加组件级测试 | 全仓库无绕过公共组件的姓名拼接 |
| TD-433-12 | Medium | 开放历史 PR 堆积（#2–#6/#20/#25/#34/#36/#37） | GitHub | 长期 OPEN，内容未知是否已进入 main | 明确“已合并/已被取代/仍有价值” | 审阅与合并风险 | Phase 11 逐个记录状态，不擅自关闭/合并 | 报告列出每个 PR 的处置建议 |
| TD-433-13 | Low | 本地全量 Playwright 并发不稳定 | `frontend/playwright.config.ts` | 并发 worker 下冷启动超时 | 串行稳定 | 本地回归误报 | `workers: 1` | 本地全量 Playwright 连续两次绿 |
| TD-433-14 | Low | `docs/` 历史报告命名不统一 | `docs/*` | 检索成本高 | V4.3.3 起统一 `V433_*` | 维护成本 | 新文档统一前缀 | 13 份交付文档齐全 |
| TD-433-15 | High | 未知币种可能落为默认 EUR 并参与换算 | `backend/app/ingestion/protocol.py`（`currency` 默认 EUR）、前端 `utils/currency.ts` | 协议未提供币种时使用默认值 | 未知币种显式标记 `currency_unknown`，不参与折算与汇总 | 可能把非欧元金额当成欧元展示 | 在导入与展示层区分“币种未知”，未知只显示原值 | 转会/薪资未知币种不出现换算后的欧元金额 |

## 本轮明确不做（需真实环境或业务决策）

- 未验证的内存偏移、向 FM27 进程写内存、修改存档：始终禁止。
- 真实历史转会若上游不提供：保持 BLOCKED，不用 Mock 冒充。
- 真实 LLM 联调无 API Key 时：Provider 代码 + Mock 测试，最终报告区分 implemented/configured/live tested。
- 自动报价/签约/出售/解约：产品规则禁止，AI 只给建议。
