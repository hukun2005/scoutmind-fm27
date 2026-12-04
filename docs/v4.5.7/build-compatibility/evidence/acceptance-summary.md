# 本机真实验收记录（Build 26797085）

- 日期：2026-12-04
- 机器：用户本机（FM27 正在运行，pid 17816）
- 构建：`26797085`（`D:\Steam\steamapps\appmanifest_4530370.acf`）
- 插件：`27.1.1+2511875`
- 读取器：`ScoutMind.LiveReader` 0.1.0（仓库 Release 构建）
- 后端：仓库 `backend`（uvicorn 127.0.0.1:8765），数据库为真实库的副本，避免影响正在运行的应用。

## 1. 修复前（复现截图）

`status --json`：

```text
state=Unsupported
message=未收录的 FM27 构建 26797085（清单已知：26577676、26620374）。拒绝读取，且不会回退到旧版本偏移量。
```

后端 `/data-hub/status`：`compatibility=unsupported`、`compatibility_state=DETECTED`、`can_sync=false`、
存档 `identity_status=unknown`、`待确认`。

## 2. 自动验证（真实内存读取）

`validate-build --build 26797085 --json`：

- verdict：`compatible`
- 布局：`FM27_1`（来自插件版本 27.1.1，未继承旧结论）
- 执行布局：与上游 `Fields.FM27` 的 50 个偏移全部相同
- 球员样本：96（身份字段有效 96，跳过 0）
- 俱乐部对象：71
- 通过项：players / execution_layout / player_identity / clubs / contracts / teams / positions / nationality
- 未自动核对：transfers（inconclusive）、game_date（inconclusive）
- `overlayWritten=true`

`status --json` 随后变为：

```text
state=Compatible
matchedRule=appId=4530370;buildId=26797085;pluginProductVersion=27.1.1+2511875
```

期间修复了一个真实缺陷：读取器输出为 camelCase（`overlayWritten`），后端按 snake_case 读取，
会出现“验证通过但未登记”。已加入字段归一化与回归测试。

## 3. 正式同步（数据库副本）

接口：`POST /data-hub/live-scan?save_file=<当前存档>`

存档：`C:\Users\hukun\Documents\Sports Interactive\Football Manager 27\games\hu kun-埃弗顿.fm`

### 第 1 次

- 状态：`PASS`
- created 21,300 / updated 35,707 / duplicates 0 / rejected 0
- players 57,066 / clubs 44 / transfers 0
- 身份：`verified`，指纹 `si:v1:file:d1ebf010...f0d1b436`（稳定）

### 第 2 次（幂等性）

- 状态：`PASS`
- created 0 / updated 57,066 / duplicates 0
- 身份指纹与第 1 次完全一致（未重复登记）
- 实例总数 69,739，与第 1 次后相同（未增长）

## 4. 数据一致性检查（同步后）

| 检查 | 结果 |
|---|---|
| `player_instances` 总数 | 69,739（两次同步后不变） |
| `(save_local_uid, uid_occurrence)` 重复 | 0 |
| `game_unique_id` 重复组 | 4,098 组 |
| 其中不同姓名的组 | 4,097（同一 UID 被不同球员复用，按 `uid_occurrence` 区分，属既有设计） |
| 其中同名但生日不同的组 | 1（Toni Micevski，2002-08-08 / 1997-06-20，建议人工核对） |
| 已验证身份 | 1 |
| `reader_compatibility` 中 26797085 verified | 1 |
| 转会记录 | 0（该构建上游 dump 不含转会历史） |

## 5. 结论

- 构建识别、自动验证、自动登记、存档身份确认、正式同步在真实 FM27 26797085 上全部跑通。
- 同步幂等：第二次导入 0 新增、0 重复。
- 限制：该构建上游 dump 不含转会历史；游戏日期未验证；本机数据库只有 1 个存档，多存档切换未实测。
