# V6.3 FINAL 实时捕获验证

日期：2026-12-07

## 1. 采集架构

```
存档文件 (FM27 .fm)
      │  mtime_ns / size 变化检测（未变化则跳过整份解析）
      ▼
PassiveTransferSyncSupervisor.sync()
      │  读取 transfer_man（只读）
      ├──────────────► Transfer / TransferClause（归一化事实）
      ▼
raw_transfer_ledger.record_observations()
      │  追加式快照（永不覆盖）
      ▼
raw_transfer_observations  +  capture_health
```

- 后台线程：`app/services/passive_transfer/runtime.py`（自适应间隔、单飞锁、generation 防串写）。
- 触发器：存档文件大小/纳秒级 mtime 变化；文件未变时直接跳过。
- 停止/暂停：调用 `mark_capture_stopped()` 把健康标记为 `STOPPED`。

## 2. 只读与不打扰约束

| 约束 | 实现 |
|---|---|
| 不修改存档 | 仅 `open(..., "rb")` 读取 |
| 不注入进程/内存 | 纯文件解析 |
| 不抢焦点/不模拟输入 | 无任何 Windows UI 调用 |
| 不要求打开转会页面 | 读取文件即可 |
| 不阻塞前端 | 后台 daemon 线程 |

## 3. 真实验收结果（静态 + 持久性）

| 存档 | 游戏日期 | 构建 | 原始交易 | 已完成 | 谈判中 | 源清空后保留 | 重复扫描新增 |
|---|---|---:|---:|---:|---:|:---:|---:|
| 布莱顿 | 2026-08-17 | 27.1.1+2511875 | 3,248 | 3,171 | 77 | 3,248 | 0 |
| 埃弗顿 | 2027-08-24 | 27.1.1+2511875 | 11,779 | 11,706 | 73 | 11,779 | 0 |

- "源清空后保留"：以空记录模拟 FM27 结束窗口清行，数据库行数不变。
- 脚本：`backend/scripts/v63_permanent_ledger_acceptance.py`（使用临时库，不碰生产库）。

## 4. 未完成项（如实声明）

**游戏运行时真人会话验收未执行。** 需要用户在 FM27 中实际推进日期并产生新交易，同时观察
`capture_health.last_scan_at` / `cumulative_saved_count` 增长。本次未进行该会话，
因此该子项状态为 `BLOCKED_BY_REAL_SAVE_VALIDATION`，不以构造数据代替。

## 5. 复核命令

```powershell
cd backend
$env:PYTHONPATH="."
python scripts/v63_permanent_ledger_acceptance.py
python -m pytest tests/test_v63_raw_transfer_ledger.py -q
```
