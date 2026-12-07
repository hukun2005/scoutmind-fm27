# ScoutMind FM27 V6.5.0 Windows 安装验收记录

- 验收日期：2026-12-07
- 验收环境：Windows 11（10.0.26300），x64
- 安装包：`release/ScoutMind-FM27-Setup-x64.exe`
- 文件大小：154,344,707 字节（147.2 MB）
- SHA-256：`f7ef6ef6f1e0f2ac3dda138ae5e8ce4c79346d500e357892d247ec4442ac5702`
- 安装包文件版本 / 产品版本：6.5.0 / 6.5.0
- 代码签名：**未签名（NotSigned）**；Windows SmartScreen 会提示未知发布者

状态口径：`PASS` / `PARTIAL` / `NOT_RUN` / `BLOCKED`。只有真实执行并有证据的项才记为 PASS。

## 1. 全新安装

| 检查项 | 状态 | 证据 |
|---|---|---|
| 安装程序启动 | PASS | `Start-Process ... -Wait` 退出码 0 |
| 静默安装完成 | PASS | `-ArgumentList '/S','/D=...'`，退出码 0 |
| 主程序存在 | PASS | `ScoutMind FM27.exe`，文件版本 6.5.0 |
| 后端组件存在 | PASS | `resources/backend/ScoutMindFM27.exe` |
| 读取器存在 | PASS | `resources/live-reader/ScoutMind.LiveReader.exe`（44,336,046 字节） |
| 前端资源存在 | PASS | `resources/frontend/index.html` |
| 桌面快捷方式 | PASS | `%USERPROFILE%\Desktop\ScoutMind FM27.lnk` 存在 |
| 开始菜单快捷方式 | PASS | `%APPDATA%\Microsoft\Windows\Start Menu\Programs\ScoutMind FM27.lnk` 存在 |

## 2. 应用启动

| 检查项 | 状态 | 证据 |
|---|---|---|
| 应用进程启动 | PASS | Electron 进程运行，窗口标题 `首页 · ScoutMind` |
| 本地后端启动 | PASS | `/api/v1/health` 返回 `status=ok, version=6.5.0, database=sqlite` |
| 前端页面渲染 | PASS | 窗口成功加载并显示首页标题 |
| 数据库自动迁移 | PASS | 空库启动后 `alembic_version = g3c4d5e6f7a8` |
| 关闭应用 | PASS | 结束进程后无残留 `ScoutMindFM27` 进程 |
| 全部页面逐一点击 | PARTIAL | 仅验证首页加载与后端接口；未逐页人工点击 |

## 3. 覆盖升级（真实用户数据）

本机存在 V6.5 之前的真实用户数据库，覆盖安装后由新版本自动升级。

| 检查项 | 状态 | 证据 |
|---|---|---|
| 旧数据库保留 | PASS | `%APPDATA%\ScoutMind FM27\data\scoutmind.db`（2,638,671,872 字节） |
| 迁移前备份 | PASS | `data/backups/scoutmind-20261207-174547.db` 已生成 |
| Alembic 升级 | PASS | 日志：`执行数据库迁移：a7c9e1f3b5d7 → g3c4d5e6f7a8` |
| 升级后可启动 | PASS | 健康检查 `version=6.5.0` |
| 历史交易保留 | PASS | 升级后转会总数 16,546，已完成 16,469 |
| 用户配置/存档身份保留 | PASS | 存档 `hu kun-布莱顿`（id=3）自动识别并加载 |
| 构造旧库升级探针 | PASS | `f2a3b4c5d6e7 → g3c4d5e6f7a8`，探针行 `upgrade_probe` 保留 |

## 4. 核心功能

| 检查项 | 状态 | 证据 |
|---|---|---|
| 球员数据 | PASS | 2,133 名球员，2,132 已关联 |
| 俱乐部数据 | PASS | 1,259 家俱乐部，中文名称来自游戏 |
| 转会数据 | PASS | 16,546 笔，接口分页与筛选正常 |
| 未知费用保护 | PASS | 租借记录 `base_fee=null`、`currency=UNKNOWN`，未写 0 |
| 真实费用读取 | PASS | 示例：Darío Osorio `base_fee=22,334,830` |
| 合同条款 | PASS | 示例：同一交易 30/60 次联赛出场费 644,273 / 1,288,547，`PARTIALLY_VERIFIED` |
| 分期记录 | PASS | 账本统计 `installments=147` |
| 原始币种 | PASS | 存档未声明币种代码，接口返回 `UNKNOWN`，未推断 GBP/EUR/USD |
| AI 学习资格 | PASS | `learning_eligible=2,057`，未验证交易不计入 |
| 数据采集健康 | PASS | `/system/data-health` 返回结构化状态（warn：1 名球员缺来源俱乐部） |
| 永久交易账本 | PASS | 16,546 笔交易、3,202 条条款，`last_run=COMPLETED` |
| 中文球员名规则 | PASS | 仅使用游戏提供的名称；未生成或翻译姓名 |

## 5. 游戏兼容性

验收时本机 FM27 正在运行：`build=26797085`、`版本=27.1.1`。

| 检查项 | 状态 | 证据 |
|---|---|---|
| 游戏安装与版本识别 | PASS | 读取器识别 `appId=4530370 build=26797085` |
| 当前存档识别 | PASS | 应用加载真实存档 `hu kun-布莱顿` |
| 静态存档读取 | PASS | 球员/俱乐部/转会/条款均可读取 |
| 运行时内存读取 | BLOCKED（按设计） | 读取器返回 `Unsupported`：构建 26797085 未收录，拒绝读取且不回退旧偏移量 |
| 修改游戏存档 | 未发生 | 读取器仅只读访问；未执行写入 |
| 不抢夺游戏焦点 | 未观测到异常 | 应用启动验证期间未向游戏注入输入 |
| 实时新交易捕获 | NOT_RUN | 未在游戏内制造新交易，无真实运行事件 |
| 游戏重启后恢复 | NOT_RUN | 未执行重启恢复验收 |
| 窗口切换/存档切换 | NOT_RUN | 未执行多存档切换验收 |

## 6. 未执行项

- 卸载程序完整流程（仅验证安装与文件布局）。
- Windows SmartScreen / 杀毒软件交互（安装包未签名）。
- 逐页 UI 交互与错误状态、空数据状态的可视化核对。
- 游戏内新交易实时捕获、游戏重启恢复、窗口切换。
- PostgreSQL 16 迁移：本机无 PG，由 CI `postgres-migrations` job 覆盖。

## 7. 结论

安装、启动、覆盖升级、真实数据读取与条款展示均有真实执行证据；运行时内存读取按设计保持关闭（当前游戏构建未收录）。
实时捕获相关项目未完成真实验收，**不得标记为 PASS**。整体发布状态为 `RELEASE_CANDIDATE`，待实时捕获真实验收与未签名安装包的 SmartScreen 确认。
