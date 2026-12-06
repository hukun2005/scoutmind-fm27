# V6.2 CI 与性能回归

## 1. 新增测试

`backend/tests/test_v62_history_sources.py`（11 项）：

- 合成索引往返解码；
- unit_bytes 不符、footer 不符、覆盖率不符、头部不符均抛 `HistoryStructureError`；
- 候选状态定级；
- 真实存档（Brighton/Everton）历史结构精确覆盖校验（缺失存档时跳过）；
- Brighton `transfer_man` 已完成行不得早于 2026-06（滚动账本回归）。

命令：

```powershell
cd backend
python -m pytest tests/test_v62_history_sources.py -q
```

结果：**11 passed**（含真实存档用例）。

## 2. 真实存档验收脚本

```powershell
cd backend
python scripts/v62_history_acceptance.py "<存档路径>" --country England
```

输出 `docs/v6.2/acceptance/brighton.json`、`everton.json`。
脚本只读存档，不写数据库、不修改存档、不操作游戏。

## 3. 性能

| 操作 | 实测 |
| --- | --- |
| 读取 + 解码 `person_record_history_ls`（1.2 MB） | 毫秒级 |
| 读取 + 校验 `person_record_history_dt`（10–17 MB） | 秒级，一次性 |
| 分区候选盘点（含 21 MB news、23 MB tc_record_man 解压） | 每档数秒 |
| 游戏进程 | 只做存在性探测，不 attach、不读内存、不抢焦点 |

- 生产链路不在每次同步时解压全部候选分区；仅按需探测。
- 无高频扫描，不影响游戏卡顿。

## 4. 全量后端测试

命令：

```powershell
cd backend
python -m pytest -q
```

结果：见 `acceptance/backend_pytest.log`（本轮执行结果记录）。

## 5. 前端 / 安装包

- 本次未改前端代码，`npm run build` 行为不变。
- 本次未改安装包脚本（工作区里 `scripts/build-installer.ps1` 的改动属于用户未提交修改，未纳入本 PR）。

## 6. 状态口径

- 真实存档测试在本机通过；CI 无存档时会**跳过**，不会伪造 PASS。
- CI 通过不等于游戏数据验收通过；本报告同时给出真实存档数字与不可读边界。
