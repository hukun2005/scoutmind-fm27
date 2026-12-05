# V6.0.1 Windows 最终发布验收

- 验收时间：2026-12-06 03:00–03:10（本地）
- 代码基线：`9038f18`（PR #71 合并后的 main）
- 状态口径：PASS / PARTIAL / FAIL / BLOCKED / NOT_RUN

## 安装包

| 项目 | 值 | 状态 |
| --- | --- | --- |
| 构建来源 | main `9038f18`，完整构建（前端 + 后端 + NSIS） | PASS |
| 文件 | `release/ScoutMind-FM27-Setup-x64.exe` | PASS |
| 大小 | 193,248,092 字节（184.3 MB） | PASS |
| SHA-256 | `41d65df9efad1dcdb53e0cdd0999685491a975d51bdc24a04cf2c655975e722b` | PASS |
| 构建时间 | 2026-12-06 03:08（本地） | PASS |
| 桌面端版本 | `6.0.1`（`desktop/package.json`） | PASS |
| 前端构建 | `vue-tsc --noEmit && vite build`，13.21 秒通过 | PASS |
| fmsave | `backend/_internal/fmsave-0.17.0.dist-info` 已打包 | PASS |
| 未签名 | 未配置代码签名证书，NSIS 提示 `NotSigned` | PARTIAL |

## 安装与运行验收

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| 干净 Windows 环境安装 | NOT_RUN | 当前只有用户正在使用的 Windows 环境，不能为了测试破坏现有安装与游戏数据 |
| 首次启动 / 数据库初始化 | NOT_RUN | 同上 |
| 安装后自动启动被动同步 | NOT_RUN | 代码路径为 `sys.frozen` 自动启动；需安装后运行验证 |
| 存档连接 / 真实解析 | PASS | 已用同一代码的真实存档只读验收（见 `REAL_SAVE_ACCEPTANCE.md`） |
| 程序重启恢复 | PASS | 等价新进程恢复检查点，0.89 秒，不重复学习 |
| 升级兼容（6.0.0 → 6.0.1） | NOT_RUN | 未执行安装升级 |
| 卸载与用户数据保留 | NOT_RUN | 未执行安装/卸载往返 |
| 数据库迁移 | PASS | CI PostgreSQL 16 迁移与 SQLite 往返均为绿 |

## 用户环境保护

- 未在本机执行安装，未覆盖任何现有数据库或配置；
- 未修改用户游戏存档；所有真实数据读取均经 SHA-256 校验的快照副本。

## 结论

- 构建、产物、依赖、版本、迁移、前端：**PASS**。
- 干净安装、升级、卸载保留数据、首次启动：**NOT_RUN**，是当前唯一未能取得的发布级证据。
- 综合状态：**PARTIAL**。
