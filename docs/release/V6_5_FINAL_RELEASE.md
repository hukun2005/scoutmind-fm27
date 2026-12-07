# ScoutMind FM27 V6.5.0 发布说明

- 版本：**6.5.0**
- 发布分支：`release/v6.5.0`
- 代码基线：`main@5b94358`（PR #81 合并提交）
- 适用平台：Windows x64
- 安装包：`ScoutMind-FM27-Setup-x64.exe`（NSIS，未签名时 SmartScreen 会提示未知发布者）
- 安装包大小：154,344,707 字节（147.2 MB）
- SHA-256：`f7ef6ef6f1e0f2ac3dda138ae5e8ce4c79346d500e357892d247ec4442ac5702`

## 1. 本版核心能力

### 1.1 逐笔转会费（真实存档验证）

| 指标 | 布莱顿（2026-08-17） | 埃弗顿（2027-08-24） |
|---|---:|---:|
| 已完成永久转会 | 2,881 | 10,918 |
| 有真实费用（KNOWN） | 351 | 1,203 |
| 俱乐部→俱乐部覆盖率 | 91.88% | 58.28% |
| 交易日 vs 加盟日一致率 | 100%（97/97） | 98.22%（881/897） |

费用单位 = 存档基础货币原值；存档未声明币种代码时，应用不推断 GBP/EUR/USD。

### 1.2 合同条款

- 出场费、国家队出场费：结构已验证。
- 二转利润分成：0–100 百分比，已验证。
- 分期：总额/期数/间隔保留原值；**每期金额与日期保持 NULL**，不用“总额 ÷ 期数”伪造。
- 租借月费：schema 36，标 `PARTIALLY_VERIFIED`。
- 未校准条款（`EXTRA_BONUS`、买断条件）：保留原值，标 `UNVERIFIED`。

### 1.3 永久交易账本

`raw_transfer_observations` 追加式快照：
`observation_key = sha256(source_type|source_record_id|status|payload_hash)`。
同一交易状态变化生成新快照，不覆盖旧报价、旧条款与旧费用。

### 1.4 未知数据保护

- `fee_state`：`KNOWN / UNRECORDED / UNKNOWN / NOT_APPLICABLE`。
- `FREE_UNVERIFIED` 不写 0；未知金额一律 NULL。
- 条款块缺失标 `NOT_STORED`，**不等于“没有条款”**。

### 1.5 AI 学习准入

只有 `verification=VERIFIED` 且 `COMPLETED` 且金额/币种/双方可追溯的交易
进入高可信学习；未校准条款与未知金额不进入。

## 2. 安装与升级

1. 运行 `ScoutMind-FM27-Setup-x64.exe`。
2. 支持选择安装目录；默认创建桌面与开始菜单快捷方式。
3. 覆盖升级保留 `%APPDATA%` 下的用户数据库与配置；卸载不删除应用数据。
4. 启动后自动执行 Alembic 迁移；迁移为增量式，不删除历史交易。

## 3. 已知限制

见 `docs/release/V6_5_KNOWN_LIMITATIONS.md`。

## 4. 验收

见 `docs/release/V6_5_WINDOWS_ACCEPTANCE.md`（安装验收结果以实际执行记录为准）。
