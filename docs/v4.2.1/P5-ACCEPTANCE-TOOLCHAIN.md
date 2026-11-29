# V4.2.1 P5 — 真实数据验收工具链

## 1. 脚本

`scripts/verify_v421_real_data.py`：纯标准库、只读、可重复运行。

```powershell
# 建议：后端指向真实存档的只读副本
python scripts/verify_v421_real_data.py --base-url http://127.0.0.1:8000 --save-id 2

# 需要真实 LLM 时追加
python scripts/verify_v421_real_data.py --base-url http://127.0.0.1:8000 --save-id 2 --run-ai
```

安全约束：

- 只发 GET；`--run-ai` 只调用一次 AI 问答，不写业务表；
- 不清空数据库、不修复、不导入、不修改任何数据；
- 单次请求默认 120s 超时，单项失败不会中断整轮。

## 2. 17 个验收项

| # | 项目 | 数据来源 |
| --- | --- | --- |
| 1 | 当前存档身份 | `/meta/bootstrap` |
| 2 | 球员总量 | `/players?limit=1` |
| 3 | 球员身份唯一性 | `/players?limit=200` 样本去重 |
| 4 | 球员字段覆盖率 | `/data-quality/trust` |
| 5 | 俱乐部归属情况 | trust `club_link` |
| 6 | CA / PA 覆盖率 | trust `ca_pa` |
| 7 | 合同数据覆盖率 | trust `contract` |
| 8 | 历史快照数量 | trust `history` |
| 9 | 转会历史可用性 | trust `transfers` |
| 10 | 数据导入耗时 | `/imports` 的 `received_at → finished_at` |
| 11 | 球员搜索耗时 | `/players?q=` |
| 12 | 球员详情耗时 | `/players/{id}` |
| 13 | 阵容分析耗时 | `/squad/overview` |
| 14 | 球员发展耗时 | `/development/board` ×3，取 P95 / 中位 |
| 15 | 引援机会查询耗时 | `/recruitment/hidden-value` |
| 16 | AI 总监任务耗时 | `/agent/director/ask`（仅 `--run-ai`） |
| 17 | 存档切换隔离 | 两个存档的球员数与 trust 人数交叉核对 |

## 3. 判定

- **PASS**：真实数据下可用且耗时达标。
- **FAIL**：不可用或超出目标。
- **PARTIAL**：可用但覆盖率/样本受限（例如合同 82%、俱乐部 0.3%）。
- **NOT_RUN**：未执行（例如未启用 `--run-ai`）。
- **BLOCKED_BY_REAL_DATA**：需要明早的真实多日期存档 / 转会记录 / 第二个存档。

脚本退出码：存在 FAIL 时为 1，否则 0，便于 CI/批处理判断。

## 4. 本次在只读副本上的结果

见 `docs/v4.2.1/acceptance/V4.2.1-ACCEPTANCE-REPORT.md`（同目录另有同名 `v421_acceptance_*.json`）。

最近一次：

| PASS | FAIL | PARTIAL | NOT_RUN | BLOCKED_BY_REAL_DATA |
| --- | --- | --- | --- | --- |
| 13 | 0 | 2 | 1 | 2 |

- PARTIAL：合同覆盖率 82.2%、俱乐部归属 0.27%；
- NOT_RUN：AI 总监（未启用 `--run-ai`）；
- BLOCKED：历史快照（只有单一 `game_date`）、转会历史（0 条）。

## 5. 明早需要真实数据才能完成的项目

1. 多 `game_date` 存档下的历史快照与成长排名。
2. 有转会记录的存档下的转会可用性与复盘。
3. 真实 LLM 配置下的 AI 总监耗时与工具调用。
4. 50,000 人且已有成长序列时的 P95（当前只读副本因 canonical 不足返回 0 人）。
5. 双存档来回切换时前端是否残留旧数据。
