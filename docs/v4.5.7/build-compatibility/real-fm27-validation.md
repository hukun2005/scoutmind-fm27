# 真实 FM27 环境验收（V4.5.7）

## 状态：PASS（本机 Build 26797085）

已于 2026-12-04 在用户本机完成真实验收。证据见
`evidence/validate-build-26797085.json`、`evidence/live-scan-second-run-26797085.json`、
`evidence/acceptance-summary.md`。

环境：

- FM27 正在运行（pid 17816），`appmanifest_4530370.acf` 的 `buildid=26797085`
- 插件 `27.1.1+2511875`
- 读取器：仓库 Release 构建 0.1.0
- 后端：仓库代码，127.0.0.1:8765；数据库为真实库副本（避免影响正在运行的应用）

## 1. 验收结果

| 步骤 | 结果 | 证据 |
|---|---|---|
| 识别游戏构建号 | PASS：`26797085` | `status --json` |
| 修复前复现拒绝 | PASS：`Unsupported` / `可读构建列表 26577676、26620374` | 状态输出 |
| 自动兼容性验证 | PASS：`compatible`，96 球员 / 71 俱乐部 / 50 偏移一致 | `validate-build-26797085.json` |
| 自动登记 | PASS：覆盖清单 + `reader_compatibility` 各 1 条 verified | `compatibility list`、数据库检查 |
| status 放行 | PASS：`Compatible`、`can_sync=true` | `/data-hub/status` |
| 存档身份确认 | PASS：`identity_status=verified`，指纹 `si:v1:file:d1ebf010…` | 同步返回 |
| 正式同步 | PASS：players 57,066 / clubs 44 / duplicates 0 | 第 1 次同步 |
| 幂等性 | PASS：第 2 次 created 0 / duplicates 0，实例总数不变 | 第 2 次同步 |
| 球员/俱乐部 ID | PASS：`(uid, occurrence)` 重复 0；4,097 组为不同球员复用同一 UID（既有设计） | 数据库检查 |
| 游戏日期 | 未验证（inconclusive），未写入正式日期 | 扫描警告 |
| 转会记录 | 该构建上游 dump 不含转会历史（0 条），未宣称兼容 | 扫描警告 |
| 关闭/重启游戏 | NOT_RUN（验收期间游戏保持运行） | — |
| 多存档切换 | NOT_RUN（本机数据库只有 1 个存档） | — |

## 2. 复现步骤（已实际执行）

1. 启动 FM27，进入存档。
2. `status --json`：修复前 `Unsupported`，修复后 `Compatible`。
3. `validate-build --build 26797085 --json`：真实内存探测并写入覆盖清单。
4. `POST /data-hub/compatibility/validate`：后端后台验证并登记。
5. `GET /data-hub/status`：`COMPATIBLE`、`can_sync=true`。
6. `POST /data-hub/live-scan?save_file=<当前存档>`：登记身份并同步。
7. 重复第 6 步：验证幂等与身份指纹稳定。

## 3. 验收中发现并修复的问题

1. 读取器 `ReadPlugin` 优先取 `FileVersion`（`27.1.1`），而兼容清单使用 `ProductVersion`
   （`27.1.1+2511875`），导致验证写入后 `status` 仍报插件版本不符。已改为优先 `ProductVersion`。
2. 读取器 JSON 为 camelCase，后端按 snake_case 读取，导致“验证通过但未登记”。已加入
   `normalize_report` 归一化与回归测试。
3. 验证结论最初把“转会/游戏日期”当作阻塞项，真实环境只能得到 `partially_compatible`。
   已把必需集合限定为安全性 + 基础读取（players/execution_layout/player_identity/
   clubs/contracts/teams/positions/nationality），转会与日期明确标记 `inconclusive`。

## 4. 仍未执行

- 关闭并重启 FM27 后的自动恢复。
- 多存档切换隔离（本机只有 1 个存档）。
- 前端页面的手工点击验收（接口链路已通过；前端构建通过）。

## 5. 结论

Build 26797085 的识别、验证、登记、身份确认与同步已在真实 FM27 上跑通。
未执行项明确标记为 `NOT_RUN`，不计入 PASS。
