# V4.3.5 Phase 7 — 已知限制与风险清单

本清单只记录**真实观测到**的限制与风险，不把未验证项写成已解决。

## A. 上游 / 真实数据限制（REAL）

| # | 限制 | 证据 | 影响 | 状态 |
| --- | --- | --- | --- | --- |
| A1 | 球员无俱乐部归属 | 埃弗顿 58,929/59,131、北京国安 18,574/18,614 球员 dump 无俱乐部字段，仅 65/25 个孤立 clubs | 阵容/俱乐部视图大面积为空 | 上游限制，保持未知，不推断 |
| A2 | 无转会 / Deal Table | 两份真实 dump `transfers=0`、`coverage.agreed_transfers=false`，上游报 `0 deal-records` | agreed/租借/买卖方验证无法进行 | BLOCKED |
| A3 | 主队/经理身份弱 | `user_club_uid=null`；经理名 `kun hu`(low) | 无法可靠判定“我的球队” | BLOCKED |
| A4 | PA 历史旧格式异常 | 早区间（2026-07-14→2027-01-09，含 `versionOk=false` 旧 dump）PA 变化 33% | 仅影响旧格式；当前构建实时复验 PA 稳定（6/56,658） | PASS（当前构建）；历史异常已记录 |
| A5 | 上游自检 `versionOk=false` | 真实扫描 warnings | 字段可靠性需逐项复核 | 已知 |
| A6 | dump 无中文名 | `name` 全为拉丁名 | 中文名依赖官方词典解析 | 覆盖 38.07% |

## B. 产品行为限制（本轮新增/确认）

| # | 限制 | 证据 | 影响 | 处置 |
| --- | --- | --- | --- | --- |
| B1 | 多存档时无法解析当前存档 | `save-identity` → `si:v1:unresolved:26620374`，`AMBIGUOUS_SAVE_FILES`，退出码 3 | 快照/自动导入被禁用 | 安全拒绝，需用户显式选择 |
| B2 | unresolved 指纹可被不同生涯复用 | 指纹只含构建号；受控实验两份真实生涯导入同一存档产生 13,703 条 `players_updated` | 跨存档混写风险 | 建议导入前强制确认/显式选择（未在本次大改） |
| B3 | 中文名覆盖非 100% | 22,510/59,131=38.07% | 61.93% 显示英文原名 | 如实展示，不翻译 |
| B4 | 备份文件参与存档判定 | `last save overwrite backup.fm` 列为候选 | 加剧 AMBIGUOUS | 建议标记为备份 |
| B5 | 旧应用库存在两个 `is_active=1` 存档 | `%APPDATA%\ScoutMind FM27\data\scoutmind.db`（2026-11-29，历史数据） | 旧数据状态 | 当前代码唯一 active（A→B→A 实测）；旧库需升级迁移 |

## C. 环境 / 发布限制

| # | 限制 | 证据 | 状态 |
| --- | --- | --- | --- |
| C1 | 安装包未签名 | `Get-AuthenticodeSignature` → `NotSigned`；无证书 | 已知，SmartScreen 会提示 |
| C2 | 干净安装/升级/卸载 | 无干净 Windows 环境 | NOT_RUN |
| C3 | 开发库 schema 陈旧 | `backend/data/scoutmind.db` 缺 `background_tasks`，默认启动报错 | 已记录；使用 `alembic upgrade head` 或打包库 |
| C4 | 旧应用库缺列 | 复制库启动日志 `no such column: agent_tasks.club_id`，Agent Runtime 恢复被跳过 | 警告非致命；生产库需迁移到 head |
| C5 | PostgreSQL | 本机未部署 | NOT_RUN（交 CI） |
| C6 | 长稳 1/4/8 小时 | 未执行 | 仅短时 soak，见稳定性报告 |
| C7 | 代码签名时间戳 | 配置了 rfc3161，但无证书 | 未生效 |

## D. 本轮明确不做的事（避免越界）

- 不实现 FM 写内存（产品定位只读）。
- 不猜测当前存档；unresolved 时保持拒绝。
- 不把 agreed 状态升级为 completed，不编造金额。
- 不用 AI 翻译球员姓名；未命中显示英文原名。
- 不为了性能牺牲身份/快照正确性；所有优化均保持匹配条件与写入行内容不变。

## E. 本轮已修复

| # | 问题 | 修复 |
| --- | --- | --- |
| E1 | 真实存档 `game_version/game_build` 导入后仍为 null | 导入时用真实载荷补全空缺字段（不覆盖非空值） |
| E2 | 真实 59k 导入过慢（635 s）且空库 59k 长时间不结束（O(n²)） | 属性值批量写 + 姓名/生日内存索引，约 4.5× |

## F. 建议的后续优先级

1. **P0**：unresolved 存档禁止自动导入（B1/B2），或将 `last save overwrite backup.fm` 标记为备份并要求显式确认。
2. **P0**：上游 PA 历史异常仅在旧格式 dump 出现；当前构建已复验稳定，无需作为阻塞项。
3. **P1**：俱乐部归属补全（A1）——依赖上游，需与 FMSuperScout 协同。
4. **P1**：导入前把数据库迁移到 head（C3/C4），并在 UI 给出可操作错误。
5. **P2**：代码签名证书（C1）。
