# 真实存档验证报告

## 环境与样本

| 项 | 值 |
| --- | --- |
| 存档 | `C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-埃弗顿.fm` |
| 文件大小 | 173,801,353 字节 |
| 游戏版本 | FM27 |
| Build | `27.1.0+2505117`（fmsave 0.17.0 未完整验证的 build，按兼容布局读取） |
| 游戏内日期 | 2027-08-24 |
| transfer_man schema | 36 |
| 版本闸门 | `OPEN` |
| 数据库 | 临时 SQLite（`%TEMP%\scoutmind_v455_verify\verify.db`），未写入用户数据库 |

## 读取结果

| 指标 | 值 |
| --- | --- |
| 声明行数 / 解析行数 | 21,608 / 21,608 |
| 空槽位 | 0 |
| 存储交易 | 11,779 |
| 已完成 | 11,706 |
| 待生效（状态 19） | 73 |
| VERIFIED | 10,659 |
| PARTIALLY_VERIFIED | 1,120 |
| 转出/租借/自由 | PERMANENT 2,076 / LOAN 788 / FREE 8,915 |
| 条款记录 | 1,232 |
| 分期记录 | 1,042 |
| 条款块状态 | NOT_STORED 10,201 / READ_COMPLETE 667 / CONFIRMED_NONE 123 / INACCESSIBLE 788 |
| 首次同步耗时 | 58.2 秒（含 10,705 个球员身份登记 + 逐笔学习） |
| 球员身份 | 10,705 个，关联 10,732 笔交易 |
| 逐笔学习事件 | 10,659（全部 `CONFIRMED` / `learning_eligible`） |
| 跳过事件 | 1,120（身份缺失或状态未完成） |
| 俱乐部关系 | 2,381（样本 ≥3 的 17 条） |
| 含金额的学习事件 | 0（币种 UNKNOWN，不学习金额） |

状态码分布：20（完成）11,706；19（待生效）73；其余状态（15/2/16/3/10/0/8/18）共 6,398 条按规则跳过，
不计入事实库。被跳过的记录保留原始行哈希，可在取证脚本中复核。

## 币种

全部 11,779 条记录的 `currency` 为 `UNKNOWN`。原因不是解析失败，而是 FM27 存档本身不声明币种，
且 `fee_raw` 为游戏原始整数单位。系统按任务书要求保持 UNKNOWN，不把未知币种当成 EUR/USD。

## 重复扫描

同一文件第二次同步返回 `UNCHANGED`，耗时 0.0 秒，说明检查点避免了重复解析整份存档。

## 可复现命令

```powershell
python <临时脚本> "C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-埃弗顿.fm"
```

脚本使用 `SCOUTMIND_DATABASE_URL` 指向临时数据库，并调用：

- `PassiveTransferSyncSupervisor.sync(...)`
- `data_intelligence.audit_save(...)`

## 结论

- 真实存档可以被只读、增量、幂等地同步；
- 交易数量、状态、验证等级、条款状态均来自实际解析，不是历史基线或模拟值；
- 币种、支付结果两项受数据源限制，已明确标记，未编造。
