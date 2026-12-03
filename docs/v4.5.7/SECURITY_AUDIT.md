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
- **V4.5.7 P0 修复：** 覆盖率接口 `/api/v1/intelligence/ledger-coverage` 与
  `/api/v1/transfer-ledger/sync` 不再接受客户端传入的 `save_path`。后端只从
  服务端可信来源（`SCOUTMIND_ACTIVE_SAVE`、存档发现结果）解析当前绑定存档，
  并由 `app/services/save_path_guard.py` 校验：绝对路径、拒绝 `..` 穿越、
  拒绝符号链接/目录联接越权、只用 FM27 存档目录、必须是普通 `.fm` 文件、
  文件主名必须匹配绑定存档身份、读取权限检查。
- 路径错误返回稳定错误码（如 `save_identity_mismatch`），错误文案不含任何服务器路径。
- 数据库访问统一使用 SQLAlchemy 参数化查询，未拼接用户输入。
- 覆盖率 `include_source_layers` 解析失败返回 `None`，不猜测。
- 金额接口对币种、汇率、日期做显式校验（非数字/非正数/非法日期返回 422）。

## 四、日志与异常

- API Token、密码、PFX 密码不写入日志。
- 真实存档只输出文件名，不上传任何数据。
- 后台异常记录类型与消息，不把完整堆栈返回给前端。
- 路径安全错误只返回通用文案，不泄露完整服务器路径（有回归测试断言）。
- 校准证据与覆盖率证据可追溯，不包含敏感路径以外的隐私数据。

## 五、数据库与迁移

- 迁移不删除历史交易、条款、学习事件与原始金额。
- 新增列有服务器默认值，已有用户配置不被改写。
- 外键与唯一约束保护重复与孤儿数据。
- 迁移在真实数据库**副本**上验证，未对用户库做破坏性测试。
- V4.5.7 新增 `a7c9e1f3b5d7`（货币 `mode`），默认 `follow_fm27`，不改写已有显示币种。

## 六、依赖安全

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| Python 依赖 CVE 扫描 | PASS | `pip-audit -r backend/requirements.txt`：No known vulnerabilities found |
| npm 依赖审计 | PASS（1 MEDIUM，ACCEPTED_RISK） | `npm audit --omit=dev`：critical 0 / high 0 / moderate 1 / low 0；唯一问题为 `echarts <6.1.0` XSS，修复需跨大版本升级到 6.1.0 |
| .NET 依赖漏洞 | PASS | `dotnet list ScoutMind.sln package --vulnerable --include-transitive`：6 个项目均无易受攻击的包 |

### 已接受的 npm 风险

- 包：`echarts < 6.1.0`（当前 5.x）
- 漏洞：Apache ECharts XSS（CVE 级别的信息泄露/脚本注入面）
- 实际暴露：图表只渲染本地数据库数值，不渲染用户可控 HTML/HTML 字符串，
  也不加载远程图表配置；应用仅监听 `127.0.0.1`。
- 缓解：不接受外部图表配置；升级到 6.x 属大版本变更，安排在发布后单独验证。
- 分级：**MEDIUM / ACCEPTED_RISK**，不阻塞发布。

## 七、安全回归测试

CI `security` Job 运行：

- `tests/test_p1_security.py`
- `tests/test_sm_phase1.py`
- `tests/test_sm004_compatibility.py`
- `tests/test_sm005_transfer_perf.py`
- `tests/test_sm007_sm009_agent.py`
- `scripts/ci/triage.py --selftest`

本轮新增 P0 路径安全专项（`tests/test_v457_path_security.py`，11 项，全部 PASS）：

| 场景 | 结果 |
| --- | --- |
| 当前合法存档允许读取 | PASS |
| 不存在存档 | PASS（拒绝 `save_path_not_found`） |
| 非当前绑定存档 | PASS（拒绝 `save_identity_mismatch`） |
| 任意系统文件 / 目录外 `.fm` | PASS（拒绝 `save_path_outside_allowed`） |
| `../` 路径穿越 | PASS（拒绝 `save_path_traversal`） |
| 符号链接/目录联接越权 | PASS（拒绝 symlink / 目录外） |
| 目录而非文件 | PASS（拒绝 `save_path_is_directory`） |
| 文件读取权限不足 | PASS（拒绝 `save_path_unreadable`） |
| 存档切换后旧路径 | PASS（拒绝旧绑定路径） |
| 多用户/跨存档交叉读取 | PASS（拒绝身份不匹配） |
| API 忽略客户端 `save_path` 且不泄露服务器路径 | PASS |

## 八、结论

| 项目 | 状态 |
| --- | --- |
| 存档只读 | VERIFIED |
| 本地服务默认回环 | VERIFIED |
| 任意路径读取（P0） | FIXED + PASS（11 项专项测试） |
| 路径穿越/符号链接/目录越权 | PASS |
| SQL 注入 | VERIFIED（参数化查询） |
| 敏感日志/路径回显 | VERIFIED（代码审查 + 测试断言） |
| Python / .NET 依赖漏洞 | PASS（0 个已知漏洞） |
| npm 依赖漏洞 | PASS（1 MEDIUM，ACCEPTED_RISK：echarts 5.x XSS） |
| 卸载数据处理 | `deleteAppDataOnUninstall=false`（保留用户数据） |
