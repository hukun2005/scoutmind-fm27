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

## 任务四复验（类型口径、学习事件与规模）

同一存档、临时数据库重新执行（脚本 `%TEMP%\scoutmind_v455_task4_verify.py`）：

| 指标 | 真实值 |
| --- | --- |
| 首次同步 | 34.34 秒 |
| 重复同步 | 0.0 秒，`UNCHANGED` |
| 落库类型（全部小写） | free_unverified 8,915 / loan 788 / permanent 2,076 |
| 学习事件 | `LOAN_COMPLETED` 788、`TRANSFER_COMPLETED` 9,871 |
| 事件交易类型 | unknown 8,119 / loan 788 / permanent 1,752 |
| 价格统计样本 | 1,203 笔（费用非空的正式转会） |
| 价格统计排除 | free_unverified 8,849 / loan 788 / pending 73（66 条未确认自由转会属于待生效，计入 pending） |
| 金额归一化 | 11,706 条交易、3 页；`unresolved_currency` 12,722，实际换算 0 条 |
| 归一化耗时 | 0.3 秒（币种全为 UNKNOWN，不做任何猜测换算） |

结论：无卖方且费用为 0 的 8,915 条交易已按任务书 4.4 降级为 `free_unverified`，
不再被当作“已确认自由转会”，也不会作为 `free` 样本进入学习或价格统计；
788 条租借生成 `LOAN_COMPLETED`；分页归一化覆盖全部已完成交易。

## FM27 游戏内货币偏好（真实读取）

真实读取本机偏好文件（只读）：

| 项目 | 真实值 |
| --- | --- |
| 目录 | `%LOCALAPPDATA%\Sports Interactive\Football Manager 27\Preferences\version 6` |
| `selected_currency.xml` | `7` |
| `currency.xml` | `0` |
| `negative_currency_format.xml` | `0` |
| 文件指纹 | `curpref:v1:e31f775578b013d5276d0e354fea01f2` |
| 索引 → ISO 映射 | `UNRESOLVED`（无可验证对照表，禁止猜测） |
| `detected_iso` | `null` |

已确认：该文件是真实、可被动读取、可检测变化的货币设置来源；但整数索引属于
游戏数据库内部编号，缺少经过验证的对照表，因此本轮**没有**把索引猜成任何币种。
已交付读取器、指纹变化检测与 API，并明确返回 `UNRESOLVED`。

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
