# V4.3.5 最终报告 — 真实 FM27 验证 / 大存档性能 / Windows 发布就绪

- 分支：`feature/v4.3.5-real-world-validation`
- 提交：`3730ff1`（本地 `1063747`，父提交对应远程 main `d2cc431`）
- PR：[#49](https://github.com/hukun2005/scoutmind-fm27/pull/49)（未合并）
- 日期：2026-11-30
- 结论：**PARTIAL**。核心修复与性能优化完成并通过自动化回归；真实 Deal Table、真实 A→B→A、干净安装、长稳为 BLOCKED/NOT_RUN，已如实记录。

## 1. 交付内容

| 文件 | 说明 |
| --- | --- |
| `backend/app/ingestion/importer.py` | 真实载荷补全存档 `game_version/game_build`；属性值批量写入；构建 `NameBirthLookup` |
| `backend/app/ingestion/identity.py` | 新增 `NameBirthLookup`；`resolve_player_instance` 支持可选 lookup（不传则走原查询） |
| `backend/tests/test_v435_save_game_metadata.py` | 2 个测试：空值补全、非空不覆盖 |
| `docs/v4.3.5/*` | 9 份阶段报告 + 本报告 |
| `desktop/package.json`、`desktop/package-lock.json` | 版本 4.3.5 |
| `CHANGELOG.md`、`README.md`、`ROADMAP.md` | 4.3.5 记录 |

## 2. 关键结果（全部来自真实环境或显式标注 SIMULATED）

### 2.1 真实 FM27

| 项 | 结果 | 状态 |
| --- | --- | --- |
| 游戏进程/构建 | `fm.exe`，26620374 / 27.1.0 | PASS |
| 版本闸门 | 26620374 放行，26577676 拒绝 | PASS |
| 真实扫描 | 埃弗顿 59,131 人 34.05 s；北京国安 18,614 人 5.32 s | PASS |
| 实时 probe（2026-12-01，已载入存档） | PASS（4.31 s） | PASS |
| 实时扫描（2026-12-01，2027-08-21） | 57,096 人，20.07 s（上游读取 8.7 s），dump 98.6 MB | PASS |
| 实时导入 | 57,096 人 / 57,096 快照，约 139 s；`game_version=27.1`、`game_build=26620374` 已落库 | PASS |
| 真实数据 A→B→A | 埃弗顿 59,130 / 北京国安 18,614 隔离导入；跨存档同名查询为 0；仅一个 active | PASS |
| PA 稳定性 | 当前构建相对 2027-05-01：6/56,658 变化 | PASS |
| 存档身份 | `AMBIGUOUS_SAVE_FILES`，`si:v1:unresolved:26620374` | BLOCKED |
| 官方中文名 | 22,510/59,131 = **38.07%**，无 AI 翻译 | PASS（部分） |
| 真实 Deal Table | 0 条 `transfers`，`agreed_transfers=false` | BLOCKED |
| 俱乐部归属 | 99.66% 为空 | 上游限制 |

### 2.2 性能

| 场景 | 前 | 后 |
| --- | ---: | ---: |
| 真实 18,614 导入 | 110.0 s | **44.9 s** |
| 真实 59,131 叠加导入 | 635.2 s（更早 761.2 s） | **139.9 s（约 4.5×）** |
| 实时 57,096 首次导入（2026-12-01） | — | **约 139 s** |
| 空库 59k 首次导入 | 20 min 未完成（O(n²)） | 已完成（139.9 s 场景） |

查询延迟（P95）：

| 规模 | 列表 | facets | 详情/成长 |
| --- | ---: | ---: | ---: |
| 48,380（REAL） | 124 ms | 48 ms | < 31 ms |
| 64,041（REAL） | 146 ms | 63 ms | < 31 ms |
| 123,171（SIMULATED） | 222 ms | 96 ms | < 31 ms |

## 3. 回归测试

| 套件 | 结果 |
| --- | --- |
| ScoutMind.FMReader.Tests | **343 PASS / 0 FAIL** |
| ScoutMind.Reader.Tests | **61 PASS / 0 FAIL** |
| 后端 pytest | **1027 collected / 1023 passed / 4 skipped / 0 failed**（新增 2 项） |
| 前端 build | PASS（`vue-tsc + vite build`） |
| Playwright | **158 passed**（3.0 min） |
| CI | run `46444965442`（head `b51343e`）**success**：PostgreSQL 迁移、.NET、前端构建、Playwright、隔离回归、后端全量全部通过 |

## 4. Windows 安装包

| 项 | 值 |
| --- | --- |
| 文件 | `release/ScoutMind-FM27-Setup-x64.exe` |
| 版本 | `4.3.5`（FileVersion / ProductVersion） |
| 大小 | 173.2 MB |
| SHA256 | `c6abaed9df48b76f3a456ef8b42c89ba163ae5fd7a01d3c519183a8134708db6` |
| 签名 | NotSigned（无证书） |
| 干净安装/升级/卸载 | NOT_RUN |

## 5. 合规自检

| 规则 | 执行 |
| --- | --- |
| 状态只使用 PASS/FAIL/BLOCKED/NOT_RUN/SIMULATED | 是 |
| 不伪造真实数据 | 是；无转会即 BLOCKED，未编造金额/日期 |
| 模拟不冒充真实 | 123k 明确标注 SIMULATED |
| agreed 不当作 completed | 是 |
| 不 AI 翻译姓名 | 是；仅用游戏官方词表/渲染缓存，未命中显示原名 |
| 不绕过版本闸门 | 是 |
| 不无限重试 | 是 |
| 未授权不合并 main | 是；仅创建 PR #49 |

## 6. 需要用户或后续处理

1. **逐人同屏抽样**：需在游戏内逐人截图与 Reader 数值对照（当前只做了跨时间点与字段一致性校验）。
2. **Reader 存档身份**：载入存档后仍为 `AMBIGUOUS_SAVE_FILES`（多存档且无文件锁），`unresolved` 指纹可被不同生涯复用；建议导入前强制用户确认/显式选择（本轮未做行为大改）。
3. **干净安装/升级/卸载与长稳**：需隔离环境与更长窗口。
4. **代码签名证书**。
5. 上游 PA 历史异常仅见于旧格式 dump；当前构建已复验稳定，无需阻塞。

## 7. 总体判定

- 自动化与真实数据侧的核心目标（真实读取、身份/快照正确性、导入性能、发布构建）已达到可发布标准。
- 真实交易、真实存档切换、安装卸载与长稳仍未闭环，因此整体为 **PARTIAL**，不宣称 PASS。
