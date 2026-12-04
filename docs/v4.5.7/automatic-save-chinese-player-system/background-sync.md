# 后台持续同步

## 1. 运行时

`backend/app/services/save_watch_runtime.py` + `datahub/live_scan.py`：

```
tick
 ├─ 探测 fm.exe 是否运行（未运行则降低轮询频率/停止）
 ├─ 探测存档文件变化（mtime/size + 存档指纹，不只看文件名）
 ├─ 读取器 scan → dump.json
 ├─ AutomaticDataImportEngine.run(save_id, dump)
 └─ 更新 MyClubContext / 缓存版本
```

## 2. 增量策略

- `player_instances.save_local_uid` 唯一键 upsert；重复导入不产生重复球员。
- 属性写入按快照（`player_snapshots` + `player_attribute_values`），未变化的比赛数据不重建球员。
- `player_availability` 追加观测，查询取最新；旧快照不会覆盖新快照（按 `observed_at`）。
- 导入任务有独立 `import_job_id` 与状态，失败不会污染已有数据。
- 前端查询缓存键包含 save + 数据版本；导入完成后失效。

## 3. 并发与代次

- 同一存档同一时刻只允许一个导入任务（数据库/运行时代次控制）。
- 存档切换时，旧任务结果按 `fm_save_id` 归属写入，不会串到新存档。
- 读取器异常/进程退出：任务标记失败，保留上一次成功数据。

## 4. 性能

| 项目 | 实测 |
|---|---|
| 完整导入 57,066 球员 + 49,548 阵容归属 | 约 2–3 分钟（本机，SQLite） |
| 导入后查询球员列表 | 毫秒级（索引 club_id / fm_save_id / full_name） |
| 后台轮询 | 游戏未运行时退避，不做全量扫描 |

未做逐帧性能剖析；`performance-report.md` 给出当前可测数据与后续采集点。
