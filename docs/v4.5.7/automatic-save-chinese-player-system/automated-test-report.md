# 自动化测试报告

## 1. 新增测试

`backend/tests/test_v457_player_club_and_chinese_search.py`（5 项，全部通过）：

| 测试 | 覆盖 |
|---|---|
| `test_loaned_in_player_shows_current_and_registered_club` | 租借加盟：当前俱乐部/注册归属/租借状态/阵容计数 |
| `test_loaned_out_player_is_not_counted_in_first_team` | 外租：不计入一线队，出现在 `loans_out` |
| `test_free_agent_has_no_club_and_is_not_a_loan` | 自由球员：无俱乐部、不伪造租借 |
| `test_search_matches_chinese_name_english_name_id_and_club` | 中文名/英文名/ID/俱乐部名搜索命中同一记录 |
| `test_player_detail_exposes_club_relation_fields` | 详情复用同一套字段 |

辅助函数 `tests/helpers.player_row` 新增可选 `ownership` 参数，用于构造读取器真实报文中的
`ownerClub` 结构。

## 2. 既有相关测试

- `test_v457_my_club_auto_detection.py`：7 项通过（存档/经理/本队/多经理/无任职/重启）。
- 全量后端套件（从 `backend/` 目录运行）：**1,337 项收集，1,330 通过，7 跳过，0 失败**。
  在仓库根目录直接运行会因 `alembic` 相对路径问题误报 1 项失败（环境问题，CI 与本地
  `backend/` 目录运行均通过）。

## 3. 真实数据验证

先在“生产库副本”验证，合并后又对**真实生产库**执行完整导入（导入前已备份）：

| 断言 | 结果 |
|---|---|
| 导入成功 | `status=PASS`，57,066 球员更新，用时 242.8 秒 |
| 俱乐部落库 | 4,366（修复前 52） |
| 已关联俱乐部的球员实例 | 52,003 / 69,739（其余为历史存档实例或无俱乐部球员） |
| 阵容归属 | 49,548（senior 34,743 / reserve 491 / youth 14,314） |
| 租借 | `loaned_in` 558，`loan_records` 558 |
| 本队识别 | 埃弗顿足球俱乐部（id 784） |
| 本队阵容 | 23 一线队 + 44 青年队 + 3 外租（Gokah→剑桥联、Moses→弗利特伍德镇、Clarke→卢顿镇） |
| 中文名 | 22,063 / 69,678（跨存档球员实体统计）；当前存档 22,069 / 57,081（38.67%） |
| 搜索 | `皮克福德` / `Pickford` / `28054565` / `埃弗顿足球俱乐部` 均命中同一球员 |

## 4. 前端

- `npx vue-tsc --noEmit`：通过。
- `npm run build`：通过。

## 5. CI

PR #63（run 47316449436）全部通过：

| Job | 结果 |
|---|---|
| Backend (pytest + migrations) | pass（54m14s） |
| .NET readers and agent | pass |
| Frontend (typecheck + build) | pass |
| Playwright (governance) | pass |
| PostgreSQL migration compatibility | pass |
| Upload / identity / agent isolation regressions | pass |
| Quality Gate (required) | pass |

## 6. 未执行

- 真实游戏内转会后的增量同步测试。
- 真实游戏退出/重启、真实双存档切换的端到端测试（NOT_RUN）。
