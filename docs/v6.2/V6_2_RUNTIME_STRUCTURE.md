# V6.2 运行时数据结构研究报告

任务书 §4 要求研究运行时全局交易数据，且只读、不注入、不改内存、不抢焦点、不操作界面。

## 1. 现有运行时探测结果（真实进程）

`runtime_memory_inspector.inspect_runtime_memory("27.1.1+2511875")` 实测输出：

```json
{
  "game_running": true,
  "processes": [{"name": "fm.exe", "pid": 8500}],
  "build": "27.1.1+2511875",
  "capability": "BLOCKED",
  "reason": "未取得该 build 交易对象的真实验证内存布局；不提供偏移，运行时交易读取保持关闭，等待独立取证。",
  "verified_offsets": {},
  "verified_rows": 0,
  "read_only": true,
  "injection": false,
  "memory_write": false
}
```

## 2. 结论

| 运行时候选 | 状态 | 说明 |
| --- | --- | --- |
| 全局历史交易集合 | `SOURCE_NOT_FOUND` | 未取得经真实样本验证的对象布局 |
| 俱乐部历史交易记录 | `SOURCE_NOT_FOUND` | 同上 |
| 球员历史转会事件 | `SOURCE_NOT_FOUND` | 同上 |
| 已完成交易事件 | `SOURCE_NOT_FOUND` | 同上 |
| 合同和条款记录 | `SOURCE_NOT_FOUND` | 同上 |
| 交易新闻/事件索引 | `SOURCE_NOT_FOUND` | 同上 |
| 交易对象关联结构 | `SOURCE_NOT_FOUND` | 同上 |

## 3. 为什么保持 BLOCKED

- 未获得该 build 交易对象的**真实验证**内存布局；没有可复现证据前，登记固定偏移会造成生产误读。
- 任务书要求“候选结构只覆盖当前窗口时必须明确标记，不能冒充历史数据源”。
  当前甚至没有候选偏移，故直接保持关闭。
- 安全约束：只读、不注入、不改内存、不抢焦点。现有实现只做进程存在性探测，不 attach、不读内存。

## 4. 后续取证前置条件

若未来要打开运行时读取，必须同时满足：

1. 该 build 的对象布局在真实样本中重复验证；
2. 能证明读取的是**历史**而非当前窗口；
3. 进程身份与内存范围校验通过；
4. 提供可回放的证据链（对象名、偏移、样本行、校验值）。
在此之前，运行时历史交易读取一律 `BLOCKED`，不得写成 `PASS`。
