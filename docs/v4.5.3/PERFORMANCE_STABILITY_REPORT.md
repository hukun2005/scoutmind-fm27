# V4.5.3 性能与稳定性报告

- 生成日期：2026-12-02
- 环境：本机真实 FM27（Build `27.1.0+2505117`），存档 174 MB 级别，玩家 79,535 人
- 保护机制实现：[`backend/app/services/passive_transfer/engine.py`](../../backend/app/services/passive_transfer/engine.py)、[`identity.py`](../../backend/app/services/passive_transfer/identity.py)

## 1. 实测性能

| 项目 | 实测值 |
|---|---|
| 快照生成（174 MB 级存档，含稳定性等待） | 约 8 秒（随磁盘变化） |
| fmsave 解析（32k 俱乐部 / 79k 球员 / 76k 合同） | **12.98 秒** |
| 首次落库（4,476 事件 + 证据 + 转换） | 约 0.5 秒（同一事务） |
| 第二次 tick（文件未变化） | **< 1 秒**，不重读 |
| 单次 tick 总耗时 | 约 22 秒（仅存档变化时发生） |
| 扫描间隔 | 自适应 60–900 秒，空闲 300 秒 |

## 2. 性能保护

1. **文件键去重**：文件未变化不重读，避免每 60 秒扫 8 万球员。
2. **CPU 采样**：`GetProcessTimes`（只请求 `PROCESS_QUERY_LIMITED_INFORMATION`），
   超过阈值（默认 85%）直接跳过本轮重读取并进入 `THROTTLED`。
3. **自适应间隔**：成功读取后回到最小间隔，空闲回到最大间隔，失败指数退避。
4. **后台线程隔离**：同步线程为 daemon，不占用 Web 请求线程；所有 DB 写入独立事务。
5. **上限保护**：`max_observations`（默认 20,000）防止异常存档打满内存。
6. **后台失败隔离**：单次异常只记录失败次数与原因，不终止线程。

## 3. 稳定性测试

| 测试 | 结果 |
|---|---|
| 单元测试（状态机/去重/身份/引擎） | 通过（见 `backend/tests/test_v453_passive_transfer.py`） |
| 快速连续两次 tick | 通过：第二次 `MONITORING`，无重复写入 |
| 游戏未运行 | 通过：`WAITING_FOR_GAME`，保留检查点 |
| 身份不确认 | 通过：`IDENTITY_AMBIGUOUS`，不写入 |
| 快照失败/读取失败 | 代码路径存在，单元测试覆盖异常分支 |
| 1 小时 / 4 小时 / 8 小时长跑 | **未在本轮执行（UNVERIFIED）** |
| 电脑重启 / Agent 重启恢复 | 机制已实现（检查点持久化 + 启动即恢复），**未做真实重启验证（UNVERIFIED）** |
| 多存档 A→B→A 隔离 | 作用域键隔离已实现并有单元测试；真实三存档切换**未执行（UNVERIFIED）** |

> 长跑与重启属于真实环境验收项，本轮没有执行窗口，因此如实标记 UNVERIFIED，
> 不引用模拟数据代替。

## 4. 安全测试

| 项目 | 结果 |
|---|---|
| Reader 只读 | 通过（仅打开快照副本） |
| 不写入 FM27 内存 | 通过（无 WriteProcessMemory） |
| 不修改存档 | 通过（源文件仅被复制） |
| 不操作游戏界面 | 通过（无键鼠/UIA 调用） |
| 不执行游戏内交易 | 通过 |
| AI 预测不回流事实库 | 通过（证据分级 + 状态机） |
| 不同存档隔离 | 通过（作用域键） |
| 进程退出后不读失效地址 | 通过（不持有任何内存地址） |

## 5. 数据库

- 新增 5 张表，索引覆盖：`(fm_save_id, transaction_status)`、`(fm_save_id, transfer_date)`、
  `(fm_save_id, player_uid)`、`(event_id, observed_at)`、`(fm_save_id, source_type)`。
- 100,000 级事件下的查询性能：**未执行压测（UNVERIFIED）**；索引设计目标为常规分页查询。

## 6. 结论

- 单次真实读取开销约 13 秒（仅存档变化时），空闲 tick 小于 1 秒：**可接受**。
- 长跑、重启、大规模压测：**UNVERIFIED**，需要在长时间真实游戏中补验收。
