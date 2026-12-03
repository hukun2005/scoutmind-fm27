# V4.5.7 安全与用户数据保护审计

- 审计日期：2026-12-03
- 范围：本地服务、数据库、FM27 存档、文件权限、API 输入

## 一、最重要的规则：存档只读

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 读取真实存档 | 只读 | `fmsave.open(..., strict=False)`，无写句柄 |
| 安全快照 | 复制后 SHA-256 校验 | 复制前后哈希一致才使用 |
| 修改游戏文件 | 无 | 不写 `Preferences`、不点击游戏 |
| 货币校准 | 只读偏好文件 + 用户确认 | 校准记录写数据库，不写游戏 |

结论：**VERIFIED**。ScoutMind 不要求用户修改存档即可使用核心功能。

## 二、本地服务访问控制

| 检查 | 结果 |
| --- | --- |
| 默认监听地址 | `127.0.0.1`（仅本机） |
| API Token | 未配置时只允许回环地址，启动日志明确提示 |
| CORS | 限制为 localhost / 127.0.0.1 开发与本地端口 |
| 上传大小限制 | 256 MB 请求与单文件上限，分块读取 |
| 并发限制 | 导入/上传分别限流，避免资源耗尽 |

## 三、输入与路径安全

- 上传文件数、字段数、字段字节数均有上限。
- 存档路径由服务发现或用户显式提供；读取前校验存在性与类型。
- 数据库访问统一使用 SQLAlchemy 参数化查询，未拼接用户输入。
- 覆盖率 `save_path` 只读；`include_source_layers` 解析失败返回 `None`，不猜测。
- 金额接口对币种、汇率、日期做显式校验（非数字/非正数/非法日期返回 422）。

## 四、日志与异常

- API Token、密码、PFX 密码不写入日志。
- 真实存档只输出文件名，不上传任何数据。
- 后台异常记录类型与消息，不把完整堆栈返回给前端。
- 校准证据与覆盖率证据可追溯，不包含敏感路径以外的隐私数据。

## 五、数据库与迁移

- 迁移不删除历史交易、条款、学习事件与原始金额。
- 新增列有服务器默认值，已有用户配置不被改写。
- 外键与唯一约束保护重复与孤儿数据。
- 迁移在真实数据库**副本**上验证，未对用户库做破坏性测试。

## 六、依赖安全

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| Python 依赖 CVE 扫描 | NOT_RUN | 本会话未安装 `pip-audit`；CI 未包含该步骤 |
| npm 依赖审计 | NOT_RUN | 未执行 `npm audit` |
| .NET 依赖漏洞 | NOT_RUN | 未执行 `dotnet list package --vulnerable` |

未执行的扫描不得写成通过。建议发布前补充：

```powershell
python -m pip install pip-audit; python -m pip_audit -r backend/requirements.txt
cd frontend; npm audit --omit=dev
dotnet list ScoutMind.sln package --vulnerable --include-transitive
```

## 七、安全回归测试

CI `security` Job 运行：

- `tests/test_p1_security.py`
- `tests/test_sm_phase1.py`
- `tests/test_sm004_compatibility.py`
- `tests/test_sm005_transfer_perf.py`
- `tests/test_sm007_sm009_agent.py`
- `scripts/ci/triage.py --selftest`

本轮本地结果见 `TEST_REPORT.md`。

## 八、结论

| 项目 | 状态 |
| --- | --- |
| 存档只读 | VERIFIED |
| 本地服务默认回环 | VERIFIED |
| 路径穿越/上传限制 | VERIFIED（现有测试 + 代码审查） |
| SQL 注入 | VERIFIED（参数化查询） |
| 敏感日志 | VERIFIED（代码审查） |
| 依赖 CVE 扫描 | NOT_RUN |
| 卸载数据处理 | 安装包设置 `deleteAppDataOnUninstall=false`（保留用户数据） |
