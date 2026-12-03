# V4.5.7 后台同步与多存档稳定性

- 验证日期：2026-12-03
- 真实环境：FM27 运行中，后台同步服务实际启动（127.0.0.1:8000）

## 一、生命周期要求与实现

| 要求 | 实现 | 状态 |
| --- | --- | --- |
| 同一状态不能有多个主线程并发写入 | `generation` + 单实例状态机 | VERIFIED（单元测试） |
| STOPPING 不得伪装成 STOPPED | 停止超时保留引用，状态保持 STOPPING | VERIFIED（单元测试） |
| 旧 generation 不得写新状态 | 写入前校验 generation | VERIFIED（单元测试） |
| 多存档数据隔离 | 状态按 `save_scope_key` / `fm_save_id` 绑定 | VERIFIED（单元测试 + 真实存档） |
| 单次失败不能永久停止服务 | 异常只记录，下次 tick 继续 | VERIFIED（tick 实测） |
| 文件读取失败不清除最近有效状态 | 无效偏好文件保留 `last_valid` | VERIFIED（单元测试） |
| 应用关闭释放资源 | stop 超时与引用清理 | VERIFIED（单元测试） |

## 二、本次真实运行观察

后台服务在真实游戏打开期间持续运行，日志可见：

- `POST /api/v1/background-sync/tick` 多次返回 `200 OK`；
- `GET /api/v1/background-sync/status` 多次返回 `200 OK`；
- 真实存档解析、身份解析、快照读取均完成，无进程崩溃；
- 货币偏好监测读取到索引 0（GBP），未修改游戏文件。

这证明短时真实运行链路可用，但**不等同于长时稳定性测试**。

## 三、长时间测试

| 测试 | 状态 | 原因 |
| --- | --- | --- |
| 1 小时连续测试 | NOT_RUN | 本会话以代码/数据验收为主，未单独计时 |
| 4 小时连续测试 | NOT_RUN | 同上 |
| 8 小时连续测试 | NOT_RUN | 同上 |

未执行的测试不写成通过。建议发布前由用户在关闭游戏后单独运行：

```powershell
# 启动后台同步后，定时记录状态
while ($true) {
  Invoke-RestMethod http://127.0.0.1:8000/api/v1/background-sync/status |
    ConvertTo-Json -Depth 4 | Out-File -Append soak.log
  Start-Sleep -Seconds 60
}
```

## 四、多存档隔离验证

自动化测试覆盖：

- 偏好文件 `last_saved_game` 指向存档 A 时，应用到存档 B 被拒绝；
- 存档 A 不因存档 B 的货币识别而产生 profile；
- 同名存档通过 `save_scope_key` 区分，不新建冲突存档；
- 跨存档身份不合并。

结果：PASS。

## 五、异常与恢复

| 场景 | 行为 | 状态 |
| --- | --- | --- |
| 游戏退出 | 不写存档作用域，只记录诊断 | VERIFIED（代码 + 单测） |
| 游戏重新打开 | 下一次 tick 恢复 | VERIFIED（代码） |
| 偏好文件损坏 | 保留最近有效快照 | VERIFIED（单测） |
| 数据库暂时不可用 | 当前 tick 失败，不永久停止 | VERIFIED（代码） |
| 应用退出 | stop 超时 + 引用清理 | VERIFIED（单测） |

## 六、结论

- 生命周期与隔离：**VERIFIED**（自动化测试）。
- 真实短时运行：**PASS**（日志证据）。
- 1/4/8 小时长时测试：**NOT_RUN**，已写入发布前检查项。
