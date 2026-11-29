# V4.2.5 真实安装版缺陷修复报告

日期：2026-11-29
环境：Windows / FM27（Steam build `26620374`，插件 `27.1.0+2505117`）
安装包：`ScoutMind-FM27-Setup-x64.exe`（V4.2.4，SHA256 `5381b4f9…`）
数据目录：`%APPDATA%\ScoutMind FM27`

## 一、结论

真实安装版暴露了两个此前自动化测试未覆盖的缺陷，均已修复并有回归测试：

| 编号 | 缺陷 | 状态 |
| --- | --- | --- |
| D-01 | 已验证的 FM27 构建被误报为“版本不支持同步” | 已修复，`bce7c2f` |
| D-02 | UI「导入数据」对真实扫描报文返回 413（1 MB 上限） | 已修复，`896c60a` |
| D-03 | 桌面端不会启动读取器，「同步游戏数据」只做连接检查 | 已在 V4.2.6 修复（见 `docs/v4.2.6/ONE-CLICK-SCAN-REPORT.md`） |

D-01 会直接禁用「同步游戏数据」；D-02 会让「导入数据」无法接收约 90 MB 的真实扫描文件。两者都只能在真实安装版 + 真实 FM27 上暴露，因此之前的验收使用的是读取器 CLI + 原始报文接口，未覆盖 UI 链路。

## 二、D-01 兼容性误判

**现象**：FM27 运行中、读取器 `status` 为 `Compatible / verified`，但 `/api/v1/data-hub/status` 返回
`compatibility=unsupported`、`can_sync=false`，界面提示“当前 FM27 版本暂不支持同步”。

**根因**：`_compatibility()` 把 `fm.exe` 的文件版本（`6000.3.18.9883062`，引擎版本）与
`reader_compatibility.plugin_version`（`27.1.0+2505117`）比较，二者命名空间不同，永远无法命中；
另外新库种子把 `26620374` 写成了 `candidate`，与 `verified-versions.json` / `config/compatibility.json` 的
`verified` 矛盾。

**修复**：
- `backend/app/datahub/game_detection.py`：从 `steamapps/appmanifest_4530370.acf` 读取 `buildid`，随 `status` 返回 `build_id`。
- `backend/app/api/routes_datahub.py`：按 `build_id` 对照兼容表；读不到构建号时返回 `unknown`（允许同步），不再误报 `unsupported`。
- `backend/app/main.py`：启动时把已有兼容记录对齐到已核对构建（`26620374` 纠正为 `verified`）。

**验证**：
- 单测：`backend/tests/test_datahub_api.py` 新增构建号解析、supported/unsupported/unknown 三分支。
- 安装版数据库副本 + 修复后源码后端：`compatibility=supported`、`can_sync=true`、`build_id=26620374`。

## 三、D-02 multipart 上传上限

**现象**：`POST /api/v1/data-hub/import` 上传真实扫描 JSON（88.6 MB）返回
`413 payload_too_large`：“数据文件超过 1048576 字节上限”。

**根因**：`read_upload_limited()` 的默认上限取 `min(max_import_bytes, max_multipart_field_bytes)`，
而 `max_multipart_field_bytes` 是普通文本字段的 1 MB 上限。Starlette 的 `max_part_size` 只约束非文件分片，
文件分片本身不受它限制，所以真正的拦截点就是这里。

**修复**：`backend/app/api/uploads.py` 中 multipart 文件默认上限改为 `max_import_bytes`（256 MB）；
文本字段仍由 `max_multipart_field_bytes` 约束，整体请求仍受 `max_request_bytes` 约束。

**验证**：新增 2 MB multipart 文件读取测试；上传加固、Phase1、P1 安全、DataHub 共 62 项测试通过。

## 四、真实扫描结果

- 首次扫描被读取器拒绝：probe 仅找到 8 名球员（阈值 20），当时存档未完全载入；重新 probe 通过。
- 重新扫描成功：`49,078` 名球员、`0` 转会，游戏日期 `2028-05-13`（来自赛程交叉校验；读档「hu kun-利兹联」）。
- 上游数据缺失按未知保留：`48,793` 人无俱乐部名称、`meta.myClub` 为空、无转会历史与逐场统计。

**扫描产物有两份，导入必须用后者**：
- `scan-<id>.json`：读取器本地信封（camelCase，`scan.scanId`），不是后端扫描协议，`/imports/scan` 会拒绝；
- `%TEMP%\scoutmind\fmreader\<时间戳>\dump.json`：FMSuperScout 原始导出（`meta` + `players`），
  由 `/data-hub/import` 自动识别并转换。本次导入使用该文件。

## 五、导入与验收状态

- 导入尝试 1（UI multipart 接口）：**FAIL**，413，对应 D-02。
- 导入尝试 2（把 `scan-<id>.json` 发给 `/imports/scan`）：**FAIL**，`invalid_payload`（缺少 `scan.scan_id/observed_at`，本地信封不是协议报文）。
- 导入尝试 3（把 `scan-<id>.json` 发给 `/data-hub/import`）：**FAIL**，`unsupported_format`（信封不是 FMSuperScout 结构）。
- 导入尝试 4（`dump.json` → `/data-hub/import`）：**PASS**，耗时 963 秒。

**导入结果（安装版存档 1）**：
- 新建球员 `48,057`、球员总数 `48,059`、快照 `48,059`、俱乐部 `33`、转会 `0`；拒绝 `0`、隔离 `0`、重复 `0`。
- 校验：`job_status / save_isolation / snapshots_written / snapshot_ownership / transfer_ownership` 全部 pass。
- 游戏时钟：`2028-05-13`，`source=snapshot`，`confidence=high`，`is_fallback=false`（不再回退系统日期）。
- 数据健康：球员 `48,059`，状态「部分缺失」（俱乐部等上游字段缺失，按未知保留）。
- 历史管线：`raw_snapshots=48,059`、`snapshots_with_game_date=48,059`、`distinct_game_dates=1`。
- 发展榜单：`total=0`、`empty_reason=single_game_date` —— 符合“同一球员需要两个以上游戏日期”的规则，不是故障。
- 可信度：CA/PA `48,059/48,059` verified，合同 `43,789/48,059` verified，俱乐部链接缺失 `61`（按未知保留）。

**V4.2.5 安装包**：
- `ScoutMind-FM27-Setup-x64.exe`（160.9 MB，未签名），SHA256
  `7aa44f13368f97411a7697a24761d6a9259cc434db70ed39f9390cfc9a1c7f9c`。
- 已放到 `C:\Users\hukun\Desktop\安装包`（旧包已覆盖），`安装说明.md` 与 `SHA256SUMS.txt` 同步更新。
- 打包后端用安装版数据库副本启动验证：`compatibility=supported`、`can_sync=true`、`build_id=26620374`、
  存档 1 球员 `48,059`、发展榜单 `single_game_date` —— 说明修复已进入发布产物。
- 覆盖安装 / 全新安装验证仍为 NOT_RUN（需要用户在本机执行）。

> 未运行项不得记为 PASS：Windows 全新安装/覆盖升级、真实 A/B/A 存档切换、真实转会分类、PostgreSQL 迁移仍为
> NOT_RUN / BLOCKED。
