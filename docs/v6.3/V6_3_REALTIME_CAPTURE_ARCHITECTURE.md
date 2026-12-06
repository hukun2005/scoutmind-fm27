# V6.3 实时捕获架构

## 架构分层

```
FM27 存档文件（transfer_man，滚动账本）
        ↓ 只读解析（PassiveTransferRuntimeReader，不写存档/不读进程内存/不抢焦点）
ExtractionResult.records（LedgerRecord，含未完成交易）
        ↓ ① 归一化入库：TransferIncrementalSyncEngine → transfer_history
        ↓ ② 原始快照：raw_transfer_ledger.record_observations → raw_transfer_observations（追加、不可覆盖）
        ↓ ③ 健康刷新：capture_health
        ↓ ④ 历史补充：注册变更（无费用）+ finances/season（聚合口径）
AI 学习（仅 COMPLETED + VERIFIED 进入金额学习）
```

## 捕获触发

- 后台存档监控：`save_watch` 轮询文件大小/mtime/SHA-256，变化即触发同步。
- 显式同步接口：`POST /transfer-ledger/sync`（只读当前绑定存档）。
- 幂等：`run_key`（文件指纹）未变则跳过整份解析；原始观测按 `observation_key` 幂等。

## 生命周期

`transfer_man` 原始状态 → V6.3 状态：COMPLETED / NEGOTIATING / AGREED / CANCELLED /
REJECTED / EXPIRED / UNKNOWN。只有 COMPLETED 且 VERIFIED 的永久/租借交易进入已完成账本与金额学习。

## 安全边界

- 只读：不修改存档、不注入、不修改游戏内存。
- 不抢占焦点、不点击 UI、不模拟键鼠。
- 失败降级：原始快照失败只记录并标记 `scan_health=FAILED`，不阻断账本事实入库。

## 缺失与后续

- 进程内高频读取（live-reader 内存对象）在 V6.3 本轮未作为主路径；当前以存档文件为权威源。
- 真实游戏进程中的长期高频稳定性需持续观察（见性能报告，标记 NOT_RUN）。
