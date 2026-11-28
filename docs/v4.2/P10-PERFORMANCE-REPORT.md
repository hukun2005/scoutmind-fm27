# V4.2 P10 — 性能排查与优化

> 原则：先测量，再修改；没有复现的问题不写「已修复」，没有真实数据的结论不写 PASS。

## 1. 结果总览

| 编号 | 问题 | 处理 | 结果 |
| --- | --- | --- | --- |
| PF-1 | 球员发展榜单 >60s 不返回 | 后端 `development_board` 全量 N+1 改为批量加载 + 纯函数计算 | **修复**：真实库 54,570 球员下 1.88s（热）/ 3.04s（冷） |
| PF-3 | 表现分析首屏串行 | 指标模板与榜单改为 `Promise.all` | **修复** |
| PF-4 | 阵容分析首屏 4 连串行 | 档案/本队/俱乐部搜索并行，只有总览等待 | **修复** |
| PF-5 | 首页同步串行 + 静默失败 | 数据中心并入并行；机会查询在阵容返回后立即启动 | **修复** |
| PF-6 | 旧请求覆盖新页面 | 阵容/发展/表现增加请求序号守卫 | **修复** |
| PF-8 | 引援隐性价值 6.26s | 属性改为按需加载（仅候选 + 位置模板字段） | **修复**：真实库 HTTP 1.30s |
| PF-2 | 数据治理接口偶发取消 | 本机真实库 2.97s / 0.53s / 3.32s，未复现取消 | **NOT_REPRODUCED**，未改代码 |
| PF-7 | 图表包体大 | chart 1,044 kB（gzip 346 kB），按需加载 | 记录，未做破坏性拆包 |

## 2. PF-1 详情

### 根因

`backend/app/analytics/development.py::development_board` 先对每个球员调用 `growth_profile`，而 `growth_profile` 内部至少执行 canonical 快照、位置、属性值、属性趋势等多条查询，形成 **N+1**。在 54,570 名球员、148,070 条快照的真实库上超过 60 秒。

### 修改

1. 一次性读取 `(instance_id, age)`，统计每个球员的快照数并取最新年龄，预筛「至少 2 个快照且年龄 ≤ 上限」。
2. 新增 `select_canonical_snapshots_bulk`：按 IN 查询批量加载快照与 canonical 行，逐球员复用同一套 canonical 选择规则（`_assemble`）。
3. 用纯函数计算时间轴、月均成长、分类、展望与建议；批量加载球员与 instance。
4. 榜单不再执行逐球员的位置属性查询（`positions` 返回 `{}`）；单人详情 `growth_profile` 不变。

### 真实性

- 真实库：save 2「真实数据样本 FMSuperScout」54,570 球员、148,070 快照、48,089 名球员有 ≥2 快照；canonical 规范化尚未覆盖的时间点仍被正确排除，因此当前榜单 total=0，不伪造成长数据。
- 单测证明批量结果与单人 `growth_profile` 的月均成长、分类、展望、首条建议完全一致。

### 测量

| 场景 | 时间 |
| --- | --- |
| 修改前（已知问题记录） | > 60s，页面不返回 |
| 修改后冷启动（直接调用，真实库） | 3.04s |
| 修改后热调用 | 1.88s |
| 其中：原始查询 0.22s / 聚合 0.02s / canonical 批量 1.21s | — |

## 3. 前端并行与请求守卫

- 表现分析：`getPerformanceMetrics()` 与 `loadBoard()` 同时发起；指标失败不影响榜单。
- 阵容分析：`loadProfiles / loadUserClub / searchClubOptions` 并行，`load()` 必须等待档案确定后执行。
- 首页：把数据中心状态并入 7 路并行；引援机会在阵容响应到达后立即请求，不再等所有接口结束。
- 发展/表现/阵容：用递增序号丢弃过期响应，避免快速切换筛选或页面时旧数据覆盖新数据。

## 3.1 PF-8 隐性价值接口（首页/引援依赖）

### 根因

`hidden_value` 用 `candidate_pool(..., load_attributes=True)` 为 54,570 名球员一次性加载全部属性值（约百万级行），而 7 条规则里只有 `cheap_and_fits` 需要属性，且只用到位置模板里的 9–10 个字段。

### 修改

1. `hidden_value` 改为 `candidate_pool(..., load_attributes=False)`，先只取快照字段。
2. 新增 `_attributes_present`：一次 `LIMIT 1` 存在性探测，替代逐人 `bool(item.attributes)` 判断规则是否可评估。
3. 新增 `_attach_fit_attributes`：只为「身价分位 ≤ 0.35 且有位置模板」的候选（并遵守 `slot` 过滤）按批加载属性。
4. `_attributes_for_snapshot_id_list` 增加 `keys` 参数，SQL 层只取位置模板涉及的字段；`CHEAP_VALUE_PERCENTILE` 常量同时用于加载门槛与规则判定，避免两处阈值漂移。

### 真实性

- 优化前后同一真实存档的命中数完全一致：`contract_expiring` 22,761、`cheap_and_fits` 10、`high_potential_low_wage` 13,929；不可评估规则同样为 `transfer_listed / minutes_played / club_league / loan_status`。
- 没有新增或伪造任何球员、评分或字段；规则未变，只是减少了读取范围。

### 测量

| 场景 | 时间 |
| --- | --- |
| 修改前 HTTP（真实库） | 6.26s |
| 修改后 HTTP 热调用 | 1.30s（两次一致） |
| 修改后直接调用 | 1.21–1.33s（旧实现 4.08s） |

## 4. 测试

| 检查 | 结果 |
| --- | --- |
| 新增后端单测 `tests/test_v42_p10_development_board.py` | PASS 2/2（批量=单人语义、年龄/快照过滤） |
| 既有后端 `test_intelligence / sm061b / sm061c` | PASS 36/36 |
| 引援相关后端用例（intelligence / sm025 / sm029 / sm021 / p10） | PASS 47/47 |
| 受影响前端用例（发展/表现/阵容/首页/状态） | PASS 21/21 |
| 全量 Playwright（P0–P10 后） | PASS 138/138（2.4m，单 worker） |
| 前端构建 `npm run build` | PASS（9.31s） |
| 全量后端 pytest | NOT_RUN（CI 中该任务历史耗时 39 分钟；本次只跑了受影响模块） |
| 真实库 API 端到端计时（uvicorn 8000 + real.db） | PASS：health 0.31s / overview 0.21s / squad 0.18s / development 2.02s / performance 0.31s / transfers 0.01s / hidden-value 1.30s |

## 5. 已知限制

- 发展榜单 total=0 是 canonical 待规范化的真实结果，不是性能失败；页面 P3 空态已说明快照要求。
- 数据质量接口的「偶发取消」未在本机复现，保持开放项，未做无依据的「修复」。
- 图表包体仍是主要体积来源（gzip 346 kB），已按路由拆分；进一步拆分需要评估 ECharts 按需引入，留待后续。
