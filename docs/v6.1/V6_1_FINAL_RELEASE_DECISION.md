# V6.1 最终发布决策

## 结论

**READY_WITH_DECLARED_LIMITATIONS**

## 已解决

1. 布莱顿当前存档已重新同步：3,171 条完成交易、2,057 条学习事件。
2. live 数据库已激活新布莱顿存档，旧 35 条残留不再作为活跃数据。
3. 历史夏窗/冬窗从 0 提升为真实注册变更：9,767 / 3,531。
4. 三窗口模型修复：历史夏窗不再被当前夏窗替换。
5. 学习事件含 window_id / season / learning_version，可追溯到 transfer_id 与 source_record_id。
6. 买入/卖出/租借/条款建议均可返回真实样本引用。
7. 两个真实存档（布莱顿、艾弗顿）完成验收。

## 未解决 / 已声明

| 项目 | 状态 | 原因 |
| --- | --- | --- |
| 历史窗口完整付费交易 | BLOCKED_BY_SOURCE | `transfer_man` 不保留已结束窗口 |
| 历史窗口费用/条款 | BLOCKED_BY_SOURCE | 注册变更没有金额和条款 |
| 金额倍数学习 | PARTIAL | 账本金额的币种未标注 |
| 用户俱乐部深度样本 | PARTIAL | 部分转会球员未绑定 PlayerInstance（布莱顿相关事件仅 1 条） |
| 存档移动身份 | PARTIAL | scope key 依赖路径，无内容指纹列 |
| 游戏运行时卡顿 | NOT_RUN | 未在比赛/连续操作中测量 |
| Windows 安装包 | NOT_RUN | 本轮未重建 |

## 不允许的替代

- 未把注册变更写成 completed transfer。
- 未使用现实数据库、网页或 LLM 补全历史。
- 未把 `transfer_man` 当前窗口数据冒充历史窗口。

## 验收证据

- `docs/v6.1/V6_1_ROOT_CAUSE_AUDIT.md`
- `docs/v6.1/V6_1_TWO_SAVE_REAL_ACCEPTANCE.md`
- `docs/v6.1/V6_1_AI_GLOBAL_SAMPLE_VALIDATION.md`
- live DB 备份：`%APPDATA%\ScoutMind FM27\data\scoutmind.db.v61-backup-*`
