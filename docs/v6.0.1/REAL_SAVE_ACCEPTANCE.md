# V6.0.1 真实 FM27 存档验收

- 验收时间：2026-12-06 02:59–03:06（本地）
- 环境：用户已打开 FM27 并载入存档；验收全程**只读**，未点击游戏、未抢焦点、未写存档。
- 状态口径：PASS / PARTIAL / FAIL / BLOCKED / NOT_RUN

## 进程与存档

| 项目 | 值 | 状态 |
| --- | --- | --- |
| 游戏进程 | `fm.exe` PID 15996，窗口标题 `Football Manager 27` | PASS |
| 存档文件 | `C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-埃弗顿.fm` | PASS |
| 文件大小 | 173,802,852 字节 | PASS |
| 源文件修改时间 | 2026-12-04 12:59:46（本地），验收期间未变化 | PASS |
| 安全快照 | 稳定性 + 复制前后 SHA-256 一致，1 次尝试成功，2.78 秒 | PASS |
| 快照 SHA-256 | `5e1c35fc7c6f281406db1de466ec5fe49419d834ba119535571ccfe64499a179` | PASS |
| 游戏构建 | `27.1.1+2511875` | PASS |
| transfer_man schema | 36（版本闸门 `OPEN`） | PASS |
| 游戏内日期 | 2027-08-24 | PASS |
| 经理俱乐部 | `649`（埃弗顿） | PASS |
| 经理俱乐部国家 | nation_id=139 → England | PASS |

## 解析与入库（临时 SQLite，不触碰用户数据库）

| 指标 | 数值 |
| --- | ---: |
| 声明行数 | 21,608 |
| 行边界解析成功 | 21,608 |
| 非转会行 | 3,431 |
| 入库交易 | 11,779 |
| 已完成 | 11,706 |
| 待生效 | 73 |
| 取消 | 5,600 |
| 重复 source_record_id | 0 |
| 身份冲突 | 0 |
| 条款总数 | 1,916 |
| 分期计划 | 1,078 |
| 含条款交易 | 940 |
| VERIFIED | 10,659 |
| PARTIALLY_VERIFIED | 1,120 |
| UNVERIFIED | 0 |
| 学习事件 | 10,659（全部 learning_eligible） |
| 俱乐部画像更新 | 13,199 |

- 解析耗时：事实读取 21.08 秒；完整账本同步 104.42 秒。
- 数据质量等级：**HIGH**（结构、行边界、去重、身份链接均通过；金额受币种限制）。
- 证据路径：`C:\Users\hukun\AppData\Local\Temp\v601_night.json`、`v601_night.sqlite3`、快照 manifest。
- 内存偏移读取：`BLOCKED`（未取得该 build 的交易对象内存布局，产品保持只读文件路径，未注入、未读写进程内存）。

## 存档身份发现

- `SaveDiscoveryService` 发现 4 个候选（含滚动备份过滤后 3 个可加载），`identity_status=ambiguous`。
- `most_likely` 正确指向 `hu kun-埃弗顿.fm`（内部元数据可读、时间最新）。
- 显式指定活动存档（等价于用户在应用内选定当前存档）后，被动引擎判定 `VERIFIED` 并正常入库。
- 结论：多存档环境必须由用户显式选定活动存档；未选定时引擎只做只读诊断，**不写入**活动事实库，符合安全设计。

## 结论

- 真实存档识别、快照、解析、条款、学习准入：**PASS**。
- 存档身份自动唯一确定：**PARTIAL**（多存档需用户显式选择）。
- 游戏内 UI 逐条交叉验证：**NOT_RUN**（未操作游戏界面）。
