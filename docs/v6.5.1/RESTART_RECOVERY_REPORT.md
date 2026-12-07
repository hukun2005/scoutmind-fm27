# RESTART RECOVERY REPORT — 重启恢复验收

脚本：`backend/scripts/v651_restart_recovery.py`
证据：`docs/v6.5.1/evidence/*_restart.json`

## 1. 验收方式

1. 从真实存档只读副本提取并写入 SQLite；
2. `session.close()` + `engine.dispose()`（等价于应用关闭）；
3. **新建 engine 与 session**（等价于应用重启）；
4. 读取永久账本、采集健康，再次执行 `reprocess_transfer_observations()`。

## 2. 结果（真实）

| 指标 | 布莱顿 | 埃弗顿 |
|---|---:|---:|
| 首次保存 | 5,850 | 18,177 |
| 重启后账本行数 | 5,850 | 18,177 |
| 重启后含原始字节的行 | 5,850 | 18,177 |
| `monitor_status` | HEALTHY | HEALTHY |
| `scan_health` | OK | OK |
| `cumulative_saved_count` | 5,850 | 18,177 |
| 重启后重解析成功 | 5,850 | 18,177 |
| 重解析失败 / 不一致 | 0 / 0 | 0 / 0 |

## 3. 已验证 / 未验证

| 场景 | 状态 |
|---|---|
| 仅重启 ScoutMind（数据库连接重建） | **PASS**（本报告） |
| 原始存档文件删除后仍可重解析 | **PASS**（`LOSSLESS_EVIDENCE_REPORT.md`） |
| FM27 继续运行、ScoutMind 重启 | `NOT_RUN` |
| FM27 正常关闭 / 重新打开 / 同档重载 | `NOT_RUN` |
| 存档切换后监控恢复 | `NOT_RUN`（不得擅自切换用户存档） |

## 4. 结论

应用重启后，永久账本、原始行字节、条款块与采集健康均可恢复，且可继续离线重解析；
游戏进程侧的重启恢复尚未真实验收，保持 `NOT_RUN`，不将其写成 PASS。
