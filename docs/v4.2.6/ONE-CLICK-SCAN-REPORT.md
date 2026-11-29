# V4.2.6 一键扫描（D-03）实现报告

日期：2026-11-29
范围：桌面端「同步游戏数据」从“连接检查”升级为“扫描 + 自动导入”。

## 一、问题

V4.2.5 及之前，桌面端只启动本地后端，不会调用 `ScoutMind.LiveReader.exe`；用户点击「同步游戏数据」
只会看到连接成功的提示，必须自己运行读取器命令，再到「导入数据」选择 `dump.json`。

## 二、实现

### 后端

新增 `backend/app/datahub/live_scan.py`：

1. `reader_executable()` 按顺序定位读取器：`SCOUTMIND_READER_PATH` → 打包布局
   `resources/live-reader/ScoutMind.LiveReader.exe` → 仓库 `release-assets/` 与 `publish/`。
2. 后台线程执行 `ScoutMind.LiveReader.exe scan --output <temp> --json`（超时 900 秒）；
   解析退出码与失败原因：无游戏 / 构建不支持 / probe 未通过分别给出可执行提示。
3. 从读取器输出或 `%TEMP%\scoutmind\fmreader\<时间戳>\dump.json` 找到本次导出。
4. 用与 `POST /data-hub/import` 完全相同的 `AutomaticDataImportEngine` 导入当前存档（独立数据库会话）。
5. 任务状态：`idle / starting / scanning / importing / done / failed`，含阶段文案、已耗时、计数、错误信息。

新增接口（`backend/app/api/routes_datahub.py`）：

- `POST /api/v1/data-hub/live-scan`：启动任务；无读取器 503，已有任务 409。
- `GET /api/v1/data-hub/live-scan`：轮询进度。

桌面启动器（`desktop-shell/main.py`）注入 `SCOUTMIND_READER_PATH`，指向安装包内的读取器。

### 前端

- `frontend/src/api/datahub.ts`：`startLiveScan()` / `getLiveScanStatus()`。
- `frontend/src/views/DataView.vue`：「同步游戏数据」按钮直接启动任务，每 2 秒轮询；
  按钮显示当前阶段并禁用重复点击；完成后自动刷新状态、数据集、数据健康与存档列表；
  进入页面时恢复仍在运行的任务。

## 三、验证

- 单元/接口测试：`backend/tests/test_v425_live_scan.py` 4 项（读取器路径、503、完整流程、probe 失败文案）
  与实际 DataHub 用例共 13 项通过。
- 真实环境（FM27 运行中，存档已载入）：对数据库副本启动源码后端并调用 `POST /data-hub/live-scan`，
  28.6 秒内完成 `starting → scanning → importing`，并正确定位
  `%TEMP%\scoutmind\fmreader\20261129-050232-730\dump.json`。
- 导入阶段复用已验证的引擎（V4.2.5 真实导入 48,059 人，963 秒，PASS）。
- 前端 `vue-tsc` + `vite build` 通过。

## 四、发布

- 版本：桌面端 `4.2.6`。
- 安装包 `ScoutMind-FM27-Setup-x64.exe`（160.9 MB，未签名），SHA256
  `b98f4b57a98c2fcc8e2a0e120050fb7d31410728fb58df437aaee7825d517c10`，
  已覆盖到 `C:\Users\hukun\Desktop\安装包`，`安装说明.md` / `SHA256SUMS.txt` 同步更新。
- 打包后端验证（4.2.6 产物，数据库副本 + FM27 运行中）：
  `GET /api/v1/data-hub/live-scan` → `200 idle`；`POST` → `starting`，28 秒内进入 `importing`
  且正确定位 `dump.json`。
- 未运行项：覆盖安装后的整链点击验证需要用户在本机执行，未记为 PASS。
