# V4.5.7 测试报告

- 测试日期：2026-12-04
- 环境：Windows 11 x64；Python 3.13.15；Node/npm；.NET 8
- 分支：`feature/v4.5.7-release-hardening`
- 数据库：真实数据库副本（11,779 条）与临时测试数据库

## 一、本地全量后端测试

| 项目 | 结果 |
| --- | --- |
| 命令 | `python -m pytest -q` |
| 通过 | 1,298 |
| 跳过 | 4（环境相关） |
| 失败 / 错误 | 0 |
| 退出码 | 0 |

首轮唯一失败为旧测试 `test_user_display_choice_is_not_overridden`，
其断言与新规格（默认跟随 FM27，旧 `source=user` 不阻止同步）冲突；
已改为“仅独立显示模式不覆盖”，并断言统一状态 `USER_DISPLAY_OVERRIDE`，
随后全量重跑 0 失败。

## 二、本轮新增专项测试

| 文件 | 数量 | 结果 |
| --- | --- | --- |
| `backend/tests/test_v457_path_security.py` | 11 | PASS |
| `backend/tests/test_v457_currency_mode.py` | 18 | PASS |
| `backend/tests/test_v457_release_hardening.py` | 6 | PASS |

覆盖：

- 路径：合法/不存在/非绑定/目录外/`..` 穿越/符号链接/目录/不可读/
  存档切换/跨用户/API 忽略客户端路径且不泄露服务器路径；
- 货币：默认跟随、EUR↔GBP、独立模式、退出独立立即重读、未知索引、
  构建不匹配、文件损坏/不可读保留最近有效值、游戏重启、多存档隔离、
  应用重启恢复、后台同步中切换、原始金额不变、旧 `source=user` 被覆盖、
  设置页自动取构建、模式切换 API。

## 三、前端与构建

| 项目 | 结果 |
| --- | --- |
| `vue-tsc --noEmit` + `vite build` | PASS（本轮重新构建） |
| 后端 PyInstaller | PASS（本轮重新构建） |
| LiveReader / Agent 发布 | PASS |
| NSIS 安装包 | PASS（180.7 MB） |
| 安装包 SHA-256 | `6287e3b6…d62068` |

## 四、真实数据验证

| 项目 | 结果 |
| --- | --- |
| 真实数据库副本迁移至 `a7c9e1f3b5d7` | PASS |
| 账本条数 | 11,779（无丢失） |
| 覆盖率接口（无客户端路径） | `declared=21,608`、`read=11,779`、`ratio=0.5451` |
| 货币偏好接口 | `build=27.1.0+2505117`、`index=0`、`detected=GBP`、`FM27_DETECTED` |
| 独立模式切换 | `USER_DISPLAY_OVERRIDE`，显示 EUR |
| 切回跟随模式 | 立即重读，`FM27_DETECTED`，显示 GBP |

## 五、依赖安全

| 项目 | 结果 |
| --- | --- |
| `pip-audit` | 0 个已知漏洞 |
| `dotnet list package --vulnerable` | 0 个易受攻击包 |
| `npm audit --omit=dev` | critical 0 / high 0 / moderate 1 / low 0 |
| npm 唯一问题 | `echarts <6.1.0` XSS，MEDIUM，ACCEPTED_RISK（仅渲染本地数值） |

## 六、Windows 安装验收

| 项目 | 结果 |
| --- | --- |
| 静默全新安装 | PASS |
| 关键文件完整 | PASS |
| 首次冷启动 + 健康检查 | PASS |
| 数据库初始化 | PASS |
| 第二次冷启动 | PASS |
| 同版本覆盖安装 | PARTIALLY_VERIFIED |
| 卸载且保留用户数据 | PASS |
| V4.5.6→V4.5.7 安装器升级 | NOT_RUN（缺旧安装器） |

## 七、稳定性与 CI

| 项目 | 状态 |
| --- | --- |
| 1 小时后台稳定性 | 见 `BACKGROUND_STABILITY.md` |
| 4 小时稳定性 | NOT_RUN |
| 8 小时稳定性 | NOT_RUN |
| GitHub Actions（7 Job） | 见 PR #61 最新 run |
| Playwright（CI） | 见 CI |

## 八、诚实声明

- 已执行并通过的测试均有命令、退出码或结果文件；
- 未执行项（4h/8h、V4.5.6→V4.5.7 安装器升级、Windows 重启后启动）
  明确标记 NOT_RUN；
- 未把模拟数据当作真实数据，未删除测试，未降低 CI 门槛。
