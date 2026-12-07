# REPOSITORY BASELINE — FM27 终极转会取证专项

- 审计时间：2026-12-07（Asia/Shanghai）
- 审计方式：本地 `git` + `gh`（GitHub CLI）实时查询
- 分支：`feature/ultimate-transfer-forensics`（自 `main@bfcaf21` 新建）

## 1. 分支与提交基线

| 项目 | 真实值 |
|---|---|
| 基线分支 | `main` |
| 基线 HEAD | `bfcaf210cbb67fc5d39ac6dc5ea579a0cedf971e` |
| 基线提交时间 | 2026-12-07 02:58:01 +0800 |
| 基线提交标题 | `Merge pull request #80 from hukun2005/feature/v62-v63-integration` |
| 本专项分支 | `feature/ultimate-transfer-forensics` |
| 工作区状态 | 干净（无未提交改动，audit 时） |

近期提交链（真实 `git log`）：

```
bfcaf21 Merge pull request #80 from hukun2005/feature/v62-v63-integration
78f1b9a docs(v6.3): 更新合并后的 CI 与发布状态
df40126 Merge pull request #79 from hukun2005/feature/v63-permanent-transfer-ledger
3878c4b merge(v6.2+v6.3): 整合 PR #78 取证成果，解决唯一文档冲突
b1e89b2 feat(v6.4): 采集完整性对账 + 无ID隔离 + 监控状态 + FINAL 报告
8eba053 test(v6.3): 同步迁移往返测试 HEAD 常量到 f2a3b4c5d6e7
71daca1 feat(v6.3): 永久原始交易观测账本 + 采集健康（先捕获后清空）
3b6a692 feat(v6.2): 历史转会数据源适配层（fmsave finances + player_season_history）
66ed118 feat(v6.2): FM27 historical transfer source inventory and boundary evidence
a8cf6ab V6.1 历史窗口恢复 + 真实注册变更 + AI 样本可追溯 (#77)
```

## 2. PR 状态（`gh` 实时）

| PR | 标题 | 状态 | 合并时间 |
|---|---|---|---|
| #78 | feat(v6.2): FM27 historical transfer source breakthrough & boundary evidence | **MERGED** | 2026-12-06T18:58:04Z |
| #79 | feat(v6.3): permanent transfer ledger | **MERGED** | 2026-12-06T18:02:37Z |
| #80 | V6.2 + V6.3 整合 | **MERGED** | 2026-12-06T18:58:02Z |
| #69 | chore(release): 版本号升级到 6.0.0 并重建安装包 | OPEN（`release/v6.0.0-installer`） | — |

本专项**不修改、不关闭、不重写** #69；不触碰 `scripts/build-installer.ps1`。

## 3. 数据库迁移链

Alembic 最新 head：`g3c4d5e6f7a8`（V6.4 capture integrity）。

链（近期）：

```
f0a2c6d81b47  transfer_source_fk
d4e5f6a7b8c9  v454_currency_engine
e1f2a3b4c5d6  (V6.2 transfer source tables)
f2a3b4c5d6e7  v63_permanent_transfer_ledger
g3c4d5e6f7a8  v64_capture_integrity
```

本专项**不新增数据库迁移**：费用语义（`fee_state`）写入既有 `transfer_history.raw_payload_json`，
避免破坏已发布迁移与用户数据库升级路径。

## 4. 已有相关实现（审计确认）

| 能力 | 代码位置 | 状态 |
|---|---|---|
| `transfer_man` 逐行遍历 + 费用/条款原始解析 | `backend/app/services/fm27_transfer_forensics/transfer_record_discovery.py` | 已实现 |
| 条款/分期展开 | `backend/app/services/fm27_transfer_forensics/transfer_clause_discovery.py` | 已实现 |
| 账本抽取（含费用、条款、分期） | `backend/app/services/transfer_ledger/extractor.py` | 已实现（本专项修正费用语义与未完成报价捕获） |
| 增量入库/幂等 | `backend/app/services/transfer_ledger/sync.py`、`repository.py` | 已实现 |
| 永久原始观测账本 | `backend/app/services/raw_transfer_ledger.py` | 已实现（本专项扩展到未完成报价） |
| 采集健康 | `capture_health`（V6.4） | 已实现 |
| fmsave 高层来源（月度净额/赛季俱乐部） | `backend/app/services/historical_transfer_sources.py` | 已实现 |
| 运行时只读探测 | `backend/app/services/fm27_transfer_forensics/runtime_memory_inspector.py` | 明确 `BLOCKED`（无验证偏移） |

## 5. 真实存档基线

| 存档 | 路径 | 游戏日期 | 版本 |
|---|---|---|---|
| 布莱顿 | `C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-布莱顿.fm` | 2026-08-17 | `27.1.1+2511875` |
| 埃弗顿 | `C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-埃弗顿.fm` | 2027-08-24 | `27.1.1+2511875` |

fmsave 版本：0.17.0（本机 Python 3.13）。

## 6. 本专项结论边界（预先声明）

- 只读：不改存档、不注入游戏进程、不抢焦点、不模拟输入。
- 不删除既有测试、不降低断言；对 `FREE_UNVERIFIED` 费用语义的修正属于**提高**正确性要求，
  已同步更新断言并新增“已验证免费转会才可写 0”的测试。
- 所有金额、条款、覆盖率均来自真实存档探针输出：`docs/ultimate_transfer_forensics/evidence/*.json`。
