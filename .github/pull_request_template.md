## 目标

<!-- 一句话说明本 PR 解决的真实问题；不要写“优化”“完善”这类无法验收的描述。 -->

## 变更范围

- [ ] 只包含本 PR 声明的功能/修复
- [ ] 没有删除或弱化既有测试
- [ ] 没有绕过 Required Checks 或分支保护
- [ ] 没有直接修改 main

## 工程验收

- [ ] 后端 `pytest -q` 全量通过（或说明未运行原因）
- [ ] 前端 typecheck + build 通过
- [ ] Playwright E2E 全量通过
- [ ] PostgreSQL migration 往返通过
- [ ] 安全回归通过
- [ ] CI `Quality Gate (required)` 在当前 Head SHA 通过

## 业务验收状态

对每一项使用：`IMPLEMENTED / TESTED / VERIFIED / PARTIALLY_VERIFIED / BLOCKED / NOT_IMPLEMENTED / NOT_VERIFIED`

| 功能 | 状态 | 证据 |
| --- | --- | --- |
|  |  |  |

> IMPLEMENTED 不等于 VERIFIED；模拟数据不等于真实 FM27 验收。

## 风险与回滚

- 数据迁移：
- 兼容性影响：
- 回滚方式：

## 未完成事项

<!-- 每项写明原因、阻塞条件、下一步。没有就写“无”。 -->
