# V4.5.1 实现说明：真实存档身份绑定、合同链验证与转会还原

本版本不重做 V4.5.0 的存档发现、快照、fmsave 接入与合同链读取，只在其上补齐四个缺口：

1. **当前存档身份**：四层身份分离、多字段匹配、写入门禁；
2. **合同链字段**：字段级状态与独立来源对照，解析成功不再等于已验证；
3. **历史转会**：合同事件与转会事件分离，只有独立证据才能生成转会；
4. **无人值守**：监控生命周期、增量读取、失败重试与重启恢复。

## 1. 四层身份

| 身份 | 作用 | 关键约束 |
|---|---|---|
| `FileIdentity` | 磁盘文件（路径、大小、mtime、文件头、SHA-256） | mtime / 文件锁只作辅助，永不作为唯一判定 |
| `SaveIdentity` | 存档逻辑身份（存档名、构建、游戏日期、内部 ID） | `logical_key` 跨保存稳定；内容哈希只属于 `file_key` |
| `RuntimeSessionIdentity` | 当前游戏会话（进程、构建、日期、经理、俱乐部） | 没有读取器证据时保持 `available=False`，不猜测 |
| `ManagerCareerIdentity` | 经理任职上下文 | 换俱乐部只改变 `career_key`，不改变 `logical_key` |

状态：`DISCOVERED / MATCHING / VERIFIED / AMBIGUOUS / STALE / MISMATCHED / UNAVAILABLE`。

规则：

- 只有 `VERIFIED` 允许自动写入活动事实库；
- `AMBIGUOUS` 允许只读研究，但禁止自动选择/覆盖当前存档；
- 同一路径内容变化（游戏保存）→ `STALE`，必须重新匹配；但重新匹配后 `logical_key` 不变
  （内容哈希只写入 `file_key`，否则每次保存都会变成“新存档”）；
- A → B → A 时，A 的 `logical_key` 必须与第一次一致，B 必须独立；
- 修改时间、文件名、文件锁只用于解释，不参与“唯一确定”。

实现：`backend/app/services/save_identity_binding.py`。

## 2. 合同链字段验证

字段状态：`VERIFIED / PARTIALLY_VERIFIED / UNCONFIRMED / INVALID / UNKNOWN`。

- fmsave 解析成功且 UID 能在球员/俱乐部表中找到 → 最高 `PARTIALLY_VERIFIED`；
- 与游戏内合同页面/独立来源逐字段一致 → `VERIFIED`；
- 与独立来源不一致 → `INVALID`；
- 缺字段 → `UNKNOWN`，不补 0；
- `event_count < chain 长度` → `UNCONFIRMED`（语义未确认，不判为数据错误）；
- 非租借球员的租借日期 → `UNKNOWN`（不适用，而不是“已验证无租借”）。

同日多俱乐部交叠审计分类：`LOAN_OVERLAP / PRE_CONTRACT / HISTORICAL_OVERLAP /
SAME_CLUB_DUPLICATE / FUTURE_REGISTRATION / PARSE_SUSPECT / UNRESOLVED`。
审计结果**不生成任何转会事件**，也不把交叠直接判为错误。

实现：`backend/app/services/contract_verification.py`。

## 3. 历史转会还原

证据来源：`CONTRACT_CHAIN / FM27_TRANSFER_HISTORY / FMSUPERSCOUT_RUNTIME /
SAVE_METADATA / OFFICIAL_EXTERNAL_SOURCE / OCR_SCREENSHOT / MANUAL_IMPORT`。

硬性规则：

1. 续约、终止、俱乐部变化、预签约、租借都不能单独生成永久转会；
2. 没有独立交易证据 → 转会数量为 0；
3. 成交日期未知 → 保留 `None`，不得用合同开始日期代替；
4. 金额未知 → `NULL`；只有来源明确为自由转会/解约时才允许 0；
5. 同一球员同一天的证据按“球员 + 事件类型 + 日期”聚合，证据合并而不是覆盖；
6. 证据之间俱乐部冲突 → `UNKNOWN_EVENT`，不拆成两笔转会；
7. 租借只生成 `LOAN_STARTED/ENDED/EXTENDED`，不计入永久转会。

实现：`backend/app/services/transfer_reconstruction.py`；
持久化：`backend/app/services/reconstruction_store.py`。

## 4. 监控与增量读取

`SaveWatchSupervisor` 在 V4.5.0 轮询组件之上增加：

- 生命周期：`WAITING_FOR_GAME → GAME_RUNNING → WAITING_FOR_SAVE → READING → COMPLETED`，
  异常进入 `READ_FAILED / IDENTITY_CONFLICT`，用户操作时 `PAUSED_BY_USER`，重启后 `RECOVERING`；
- 只处理通过一致性校验的快照；
- 同一快照 SHA-256 只读一次；重复运行幂等；
- 读取失败保留待处理快照，下一轮自动重试；
- 增量比较按“球员 UID → 合同记录指纹”，输出新增球员、新合同、消失记录、完全消失球员；
- 身份非 `VERIFIED` 时进入 `IDENTITY_CONFLICT`，不自动读取写入。

实现：`backend/app/services/save_watch_supervisor.py`；
托管：`backend/app/services/save_watch_runtime.py` 提供后台线程与状态持久化，
由桌面运行时/Agent 调用 `/save-watch/start|stop|pause|resume|tick` 控制。

## 5. AI 学习安全

- 只有 `VERIFIED / PARTIALLY_VERIFIED` 合同事件进入俱乐部画像；
- 输出分层：`REAL_FACT / OBSERVED_FACT / DERIVED / INFERRED / PREDICTED / UNKNOWN`；
- 样本少于 20 条时比率返回 `None` 并标记 `UNKNOWN`；
- 工资只用于工资区间，**禁止**推导转会费；
- `assert_not_fact_layer()` 阻止 `DERIVED/INFERRED/PREDICTED` 写入真实事实库。

实现：`backend/app/services/club_contract_profile.py`。

## 6. 数据库与 API

迁移 `d6e7f8a9b0c1` 新增三张表（不重建既有表）：

- `save_binding_records`：身份匹配结论与证据（只追加）；
- `transfer_evidence_records`：独立证据（按内容指纹幂等）；
- `reconstructed_transfer_events`：有证据支持的转会事件，`(save_id, dedupe_key)` 唯一。

只读接口（`routes_real_save.py`）：

- `GET /api/v1/save-status/overview`
- `GET /api/v1/save-identity/binding`
- `GET /api/v1/transfer-reconstruction/events`
- `GET /api/v1/transfer-reconstruction/summary`
- `GET /api/v1/club-contract-profiles`
- `GET /api/v1/save-watch/status`
- `POST /api/v1/save-watch/start|stop|pause|resume|tick`

前端在「存档管理」页新增“真实存档状态”面板，明确显示 `AMBIGUOUS` 只能只读研究，
`PARTIALLY_VERIFIED` 不会显示为已完成。

## 7. 真实审计结果（本机 FM27）

见 [REAL_SAVE_AUDIT.md](REAL_SAVE_AUDIT.md)。关键结论：

- 3 个可加载存档、无运行时证据 → 身份 **AMBIGUOUS**，禁止自动写入；
- 真实快照：79,535 球员、75,810 合同、72,647 有链球员、83,981 条链记录；
- 149 个真实样本字段验证：0 个 `VERIFIED`（缺少游戏内对照）、1,522 个 `PARTIALLY_VERIFIED`；
- 377 名同日多俱乐部交叠：59 租借、29 预签约、289 待判（不判为错误、不生成转会）；
- 84,858 条合同链派生事件，转会类 0；独立证据还原转会 0；
- 2,975 条俱乐部变化没有交易证据，只作为候选，不计入转会。

## 8. 限制与待验证项

- 本执行环境没有 FM27 读取器/内存导出，无法证明游戏内实际载入的存档 → 身份保持 `AMBIGUOUS`；
- 没有游戏内合同页面访问权限，字段无法升级为 `VERIFIED`；
- 没有真实转会页面/OCR 证据，历史转会数量必须为 0；
- Desktop Agent 的 C# 宿主命令未在本版本修改；监控宿主已实现并通过测试，
  需要由桌面运行时注入读取回调后接入正式生命周期。
