# V4.5.0 真实存档自动发现与合同链事件管道

本版本只做一件事：把**本机真实 FM27 存档**安全地读进 ScoutMind，并把“合同历史链”
与“历史转会账本”严格分开。所有结论都以可核查的文件哈希、fmsave 读取结果和数据库计数为依据。

真实验收结果见 [REAL_SAVE_EVIDENCE.md](./REAL_SAVE_EVIDENCE.md)（2026-12-02 本机实测）。

## 1. 服务边界

| 模块 | 职责 | 不做什么 |
| --- | --- | --- |
| `services/save_discovery.py` | 扫描 Documents / OneDrive / Steam Cloud / LocalAppData Cloud / Saved Games / 游戏设置，枚举 `.fm/.sav`，读取大小、时间、文件头、可选 fmsave 元数据 | 不凭文件名认定“当前存档”；证据不足时 `current=None` |
| `services/save_snapshot.py` | 稳定性检测 + 只读分块复制 + 复制前后哈希校验 + manifest | 不修改/删除/覆盖源存档，不解除游戏文件锁，不交付不一致副本 |
| `services/save_watch.py` | 轮询大小/mtime，发现变化后创建快照，按 SHA-256 去重；可把基线与哈希持久化，进程重启后继续 | 不在磁盘未更新时把进程内状态当作已落盘事实 |
| `services/contract_events.py` | 合同链 → `CONTRACT_* / LOAN_* / PRE_CONTRACT_SIGNED / CLUB_CHANGED / UNKNOWN_EVENT` | 绝不从合同链生成 `TRANSFER_*`；不把工资当转会费；合同开始日期不当成交日期 |
| `services/contract_history.py` | 快照元数据与事件幂等入库（`save_snapshots` / `contract_events`） | 不接收伪造金额；`fee_amount` 必须为 NULL |
| `api/routes_contract_history.py` | 只读查询事件、统计与快照 | 不提供伪造事件写入接口 |

## 2. 安全复制协议

每次复制执行：

1. 读取源文件大小、mtime_ns、SHA-256；
2. 只读共享分块复制到 `.partial`，`fsync` 落盘；
3. 再读源文件大小、mtime_ns、SHA-256；
4. 仅当复制前后源状态一致且副本哈希等于源哈希时，原子重命名为正式快照；
5. 任一条件失败即删除临时文件并重试；超过尝试次数返回 `inconsistent`，不交给 fmsave。

游戏运行期间无法证明一致时，结果就是失败，而不是“尽力而为”的成功。

## 3. 合同链 ≠ 转会账本

| 合同链事实 | 允许派生 | 禁止推断 |
| --- | --- | --- |
| 同一俱乐部后续合同 | `CONTRACT_RENEWED` | 转会 |
| 不同俱乐部合同记录 | `CLUB_CHANGED` | `TRANSFER_COMPLETED`、转会费、成交日期 |
| 合同开始日期晚于游戏日期 | `PRE_CONTRACT_SIGNED` | 已完成的转会 |
| `on_loan=true` | `LOAN_STARTED`（有日期时） | 永久转会 |
| 结束日期早于游戏日期 | `CONTRACT_TERMINATED`（不区分到期/解约） | 自由转会或解约原因 |
| 同日多俱乐部交叠（≥3 个俱乐部） | `UNKNOWN_EVENT` | 连续注册或连续转会 |
| 金额、交易方式未知 | `NULL` | 0、工资、估算值 |

事件表保留 `evidence_source`、`derivation_rule`、`verification_status`、`chain_index`
与 `raw_record_json`，任何一条都能回溯到快照与原始链记录。

## 4. 验证状态

* `VERIFIED`：已与独立来源（游戏界面/内存）核对；本管道不会自行给出。
* `PARTIALLY_VERIFIED`：球员/俱乐部身份可解析、日期结构有效，但字段仍来自 fmsave 标注为
  `unconfirmed` 的读取结果。
* `NOT_VERIFIED`：字段缺失、身份未解析或存在歧义。

## 5. 本机真实验收摘要（2026-12-02）

| 项目 | 结果 |
| --- | --- |
| FM27 Build | `27.1.0+2505117`（`known_build=false`） |
| 游戏日期 | `2027-08-24` |
| 发现存档 | 4 个 `.fm`（含 1 个滚动备份） |
| 当前存档身份 | `ambiguous`（3 个可加载候选；使用最可能候选研究，未验证） |
| 安全快照 | `verified`，SHA-256 前后一致 |
| fmsave | `0.17.0`，37 个 reader 全部 `ok` |
| 球员 | 79,535 |
| 合同 | 75,810 |
| 有合同链球员 | 72,647（83,981 条链记录） |
| 100 人样本 | 覆盖 397 条链记录、433 条派生事件，全部 `PARTIALLY_VERIFIED`，费用全为 NULL |
| 入库 | 88,021 条合同事件；`TRANSFER_*` = 0；`fee_amount != NULL` = 0 |

字段完整性（有链球员，72,647 为分母）：

* `player_uid` 100%、`player_name` 99.95%、`club_uid/club_name/wage/start` 99.94%
* `end` 88.3%、`kind` 97.2%、`clauses` 74.2%、`event_count` 99.94%
* 链记录缺俱乐部 1 条、缺开始日期 0 条；开始日期晚于结束日期 2 条
* 同日多俱乐部交叠球员 370 人（不判定为转会）
* 租借球员 868 人，租借日期缺失 0，母俱乐部与当前俱乐部一致 868/868

## 6. 未完成与阻塞

* **当前存档身份未验证**：多个存档共存，缺少进程内 ID/会话证据；不擅自替换。
* **游戏界面交叉验证（M）**：未自动操作 FM27 界面，状态 `BLOCKED`。
* **FMSuperScout 内存交叉验证（P）**：没有可用内存 dump，状态 `BLOCKED`。
* **OCR 备用路线（Q）**：未启动，状态 `NOT_STARTED`。
* **独立解析器（O）**：fmsave 已成功读取全部标准 reader，无需启用，状态 `NOT_STARTED`。

## 7. 运行方式

```powershell
# 仅读取并生成证据（不写数据库）
backend\.venv\Scripts\python.exe scripts\fmsave_real_save_probe.py

# 同时把快照与合同事件写入本地 ScoutMind 数据库
backend\.venv\Scripts\python.exe scripts\fmsave_real_save_probe.py --ingest
```

fmsave 是可选依赖（不进入后端必需 requirements）：

```powershell
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-fmsave.txt
```

证据 JSON 默认写入 `artifacts/v4.5.0/real-save/`，已被 `.gitignore` 排除（包含球员姓名与
本机路径）；仓库内只保留聚合后的 Markdown 报告。

## 8. 性能与稳定性

* 单次真实存档验证约 87 秒（其中 `validate_save` 约 78 秒）；入库 8.8 万条约 6 分钟。
* 快照只在大文件变化时创建，`SaveWatchService` 用 SHA-256 抑制重复快照。
* 全部写入都是本地 SQLite 事务；未引入外部队列或常驻高 CPU 任务。
