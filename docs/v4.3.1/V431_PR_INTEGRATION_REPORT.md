# V4.3.1 PR 整合报告

日期：2026-11-29

## 一、整合结论

| 项目 | 决策 |
| --- | --- |
| PR #41 | 不单独合并、不关闭；其 68 个文件全部包含在 PR #42 |
| PR #42 | 作为唯一集成流保留，后续 V4.3.1 提交追加在其后续分支 |
| 机械合并 | 未执行 |
| 历史迁移 | 未修改 |
| 已有测试 | 未删除、未降低断言 |
| 不可逆 Git 操作 | 未执行 |

## 二、逐项差异比较

| 维度 | PR #41 | PR #42 | 处理 |
| --- | --- | --- | --- |
| 变更文件 | 68 | 220（含 #41 全部） | 保留 #42 |
| 数据模型 | V4.2 状态/信任/决策轨迹 | 追加 `squad_diagnostics`、`manager_career_spells`、`decision_records`、市场知识表 | 全部保留 |
| API | 工作台、信任、决策 | 追加 `/squad/career`、`/squad/diagnostics`、LangGraph 任务 API | 全部保留 |
| 前端 | 工作台、状态体系、`PlayerName` 基线 | 追加导演视图、专业 Agent、决策复盘 | 全部保留 |
| 迁移 | 至 V4.2 对应版本 | head `f7a8b9c0d1e2` | 未新增迁移；本轮无 schema 变更 |
| 测试 | V4.2 回归 | V4.3 951 项 | 保留并新增 13 项 |

## 三、本轮整合中出现的真实冲突

1. `backend/app/analytics/squad.py`：V4.3 修改过阵容缺口计数；中文姓名补丁也改该文件。
   - 处理：`git apply --3way` 干净应用，两处改动均保留（缺口按球员计数 + 输出 `name_zh`）。
2. `scripts/build-desktop.ps1`：V4.3 与中文姓名补丁同时追加 PyInstaller 数据。
   - 处理：三方合并后同时包含 LangGraph 运行时与本地化词表。
3. `backend/app/analytics/players.py`：V4.3 未改动，补丁直接应用。
4. `frontend/src/views/DirectorView.vue`：V4.3 新增导演视图，中文姓名补丁未覆盖。
   - 处理：本轮补齐 `PlayerName`、`name_zh` 与身份/俱乐部展示。

## 四、姓名显示链路整合

- 后端统一从 `app.localization` 输出 `name_zh / name_original / name_language / name_source / name_verified`。
- 前端统一使用 `PlayerName` 或 `playerDisplayName`：
  - 首页、阵容、球员探索、球员详情、对比、转会市场、球探报告、发展、历史转会、关注名单、AI 总监、搜索。
- 身份匹配仍以 `instance_id` / `save_local_uid` 为准，姓名只用于展示与搜索，不进入主键。

## 五、真实数据验证边界

- SQLite / PostgreSQL 结构兼容：本轮无 schema 变更，沿用 V4.3 已验证迁移。
- 真实 FM27 经理身份、真实 A/B/A 切换、游戏界面中文姓名逐人对照：`BLOCKED` / `NOT_RUN`。
- 真实存档数据（52,348 名球员）用于中文姓名覆盖率验证，结果见中文姓名报告。

## 六、结论

PR #41 与 #42 不存在需要保留的功能分叉；以 #42 为集成基线不丢失任何 #41 功能。中文姓名与 V4.3 代码合并后，后端定向测试与前端构建均通过。
