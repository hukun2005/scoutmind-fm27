# V4.4.0 数据来源与覆盖报告

## 来源能力（代码常量）

| key | 名称 | 状态 | 支持历史 | 原因 |
|---|---|---|---|---|
| `csv_json_import` | CSV / JSON 历史转会导入 | AVAILABLE | 是 | 真实导入通道，按来源记录号与多字段去重 |
| `deal_table` | LiveReader Deal Table | BLOCKED | 否 | FM27.1 `LAYOUT_UNSUPPORTED`，身份匹配 0 |
| `save_parse` | FM27 存档解析 | BLOCKED | 否 | 交易结构未完成字段级验证 |
| `screen_capture` | 界面 OCR | UNSUPPORTED | 否 | 无转会历史 OCR 管道 |

## 覆盖状态语义

| 状态 | 含义 |
|---|---|
| NOT_SCANNED | 尚未扫描 |
| SCANNING | 扫描中 |
| PARTIAL | 只覆盖部分已确认范围 |
| COMPLETED | 确认完整扫描（当前不会出现） |
| BLOCKED | 来源阻断 |
| UNSUPPORTED | 来源不支持 |
| UNKNOWN | 无法确认 |

## 覆盖不能反推全球

`recompute_coverage` 只按**已存在**的 `transfer_history` 行聚合国家/联赛/俱乐部；
没有出现的范围不会被标记为“已扫描”或“覆盖为 0”，全局状态保持 `PARTIAL`/`UNKNOWN`。

## 真实环境结论（沿用 V4.3.7 基线）

- 真实存档 A：`hu kun-埃弗顿.fm`，57,081 球员；
- 真实存档 B：`hu kun-北京国安.fm`，18,614 球员；
- Deal Table 仍为 `LAYOUT_UNSUPPORTED`；
- 历史转会自动来源仍为 `BLOCKED`；
- 未导入真实转会文件时，全球覆盖不能宣称完成。

## 前端呈现

`MarketLearningPanel.vue` 分别显示：已发现 / 已采集 / 已验证完成 / 条款记录 / 全球覆盖，
并对每个来源显示状态与原因；底部固定提示“全球完整采集尚未完成”。
