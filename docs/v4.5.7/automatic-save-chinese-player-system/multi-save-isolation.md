# 多存档隔离

## 1. 隔离键

- 所有业务表以 `fm_save_id` 分区：`player_instances`、`clubs`、`squad_assignments`、
  `player_availability`、`loan_records`、`player_snapshots`。
- 存档身份由 `save_identities` 指纹确定，不使用文件名。
- `MyClubContext` 的 `context_version` 随存档切换递增，前端缓存按版本失效。

## 2. 姓名与存档

姓名词典是**全局显示资源**（同一球员在哪个存档里都叫同一个中文名），但：

- `Player.name_zh` 属于球员实体（跨存档共享身份）；
- 球员的俱乐部、租借、阵容归属全部按 `fm_save_id` 隔离；
- 中文名更新不会修改 `player_instances.club_id` 或转会历史。

## 3. 并发场景

| 场景 | 处理 |
|---|---|
| 切换存档时旧导入未完成 | 结果写入旧 `fm_save_id`，新存档上下文不读取 |
| 后台任务重复启动 | 运行时按存档加锁，重复请求合并 |
| 游戏突然退出 | 任务失败标记，不提交半成品上下文 |
| 旧快照晚到 | 按 `observed_at` 取最新，旧值不回滚新值 |

## 4. 测试

- `backend/tests/test_v457_my_club_auto_detection.py`：不同存档的经理/俱乐部/阵容互不影响。
- 既有导入测试：同一 UID 在两个存档中产生两条 `player_instances`，互不覆盖。

## 5. 真实环境

本机存在 4 个真实存档（埃弗顿、北京国安、大连、备份）。本轮对埃弗顿存档做了完整真实验证；
第二个存档的真实切换验证状态见 `release-readiness.md`。
