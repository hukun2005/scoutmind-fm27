# V6.0.1 Windows 安装最终报告

- 构建时间：2026-12-06 12:08（Asia/Shanghai）
- 状态口径：PASS / PARTIAL / FAIL / BLOCKED / NOT_RUN

## 1. 构建产物

| 项目 | 值 |
| --- | --- |
| 版本 | 6.0.1 |
| 代码提交 | `22e0f0916d73a1ec6cad2881610128bd363ea363`（PR #73 head，含最终导航与身份修复；PR 已合并为 `b20845a2042a9846da7fa66a17c888e46528fbc4`，代码树一致） |
| 安装包 | `release/ScoutMind-FM27-Setup-x64.exe` |
| 大小 | 193,248,634 字节（184.3 MiB） |
| SHA256 | `16535c0ecf0d7e49fd21e326fc18a7cee17925424e78833e3dfbbad7842b02e8` |
| 签名 | 未签名（NotSigned；SmartScreen 会提示未知发布者） |
| 内置 fmsave | 0.17.0 |
| Reader / Agent | `ScoutMind.LiveReader.exe` 44,336,043；`ScoutMind.Agent.exe` 44,412,744 |
| 前端 | `npm ci && npm run build` 成功（vue-tsc + vite，2457 modules） |
| 后端 | PyInstaller 成功，含 alembic 与 fmsave |
| SHA256SUMS | 已写入 `release/SHA256SUMS.txt` |
| 前端包校验 | `index-BaZRr95G.js` 含新导航字符串「二级页面」，且旧「高级诊断」分组文案已不存在 |

构建命令：`pwsh -NoProfile -File scripts/build-installer.ps1`。

## 2. 安装验收

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| 干净安装 | NOT_RUN | 当前只有用户正在使用的 Windows 环境，且 ScoutMind 与 FM27 均在运行；不得覆盖用户数据库 |
| 首次启动 | NOT_RUN | 同上 |
| 数据库初始化 | NOT_RUN | 同上 |
| 存档连接 | NOT_RUN | 真实存档识别已由只读快照验证，但未通过安装包验证 |
| 后台同步自动启动 | NOT_RUN | 机制已由源码路径验证，未在安装包环境验证 |
| AI 推荐 | NOT_RUN | 未在安装包环境验证 |
| 程序重启 | NOT_RUN | 同上 |
| 旧版升级 | NOT_RUN | 无独立环境 |
| 卸载 | NOT_RUN | 无独立环境 |
| 用户数据保留 | NOT_RUN | 无独立环境 |

## 3. 发布判断

- 安装包构建：**PASS**（可复现的 SHA256、内置依赖完整）。
- 安装/升级/卸载验收：**NOT_RUN**。这是发布决策中的明确限制，不构成代码失败。
- 禁止为了验收在用户当前环境执行安装或覆盖数据库。
