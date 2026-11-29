# V4.2.7 存档身份确认（“待确认”转“已确认”）报告

日期：2026-11-29
触发：真实安装版中“当前存档”一直显示 `待确认`。

## 一、原因

- 后端 `save_identities` 表为空：桌面端此前没有登记存档身份的链路，一键扫描只做扫描 + 导入。
- 读取器 `save-identity` 判定 `AMBIGUOUS_SAVE_FILES`：存档目录存在多个 `.fm` 文件
  （`hu kun-利兹联.fm`、`(v02)`、`(v03)`），缺少 `GAME_INTERNAL_SAVE_ID` / `WORLD_ID`，
  无法自动认定当前载入的是哪一个；`--save-file` + `--verify` 也被读取器拒绝升级
  （`CURRENT_SAVE_UNCONFIRMED`）。
- 后端规则允许“用户确认 + 存档文件证据”升级为 `verified`，但此前没有 UI 触发该确认。

## 二、实现

### 后端

- `backend/app/datahub/live_scan.py`
  - `save_directories()` / `list_save_files()`：列出 FM27 存档目录（含 OneDrive 重定向与 2027 别名）下的 `.fm`。
  - `resolve_save_file()`：只接受真实存在于存档目录内的 `.fm`，防止任意路径。
  - `_ensure_identity()`：已有 `verified` 身份直接复用；用户选择存档文件时，调用读取器
    `save-identity --save-file`，登记次要证据（`save_file_metadata` / `save_file_hash`），
    再以 `user_confirmed` 人工确认升级为 `verified`。
  - 导入时携带 `identity_id`，把本批快照绑定到已确认身份。
- `backend/app/api/routes_datahub.py`
  - `GET /api/v1/data-hub/save-files`：候选存档列表（名称、路径、大小、修改时间）。
  - `POST /api/v1/data-hub/live-scan?save_file=...`：可选指定当前存档；非法路径 422。

### 前端

- 「同步游戏数据」在 `save.recognized=false` 时先弹出“确认当前存档”对话框，按修改时间倒序列出存档，
  默认选中最新；确认后携带该文件启动扫描。
- 确认一次后身份为 `verified`，后续同步不再询问；`数据健康 / 游戏连接` 中显示“已识别”。

## 三、验证

- 单元/接口：`backend/tests/test_v425_live_scan.py` 新增存档列表与路径校验、身份登记与人工确认、
  已确认后复用共 3 项；与存档身份、DataHub 用例合计 36 项通过。
- 真实环境（FM27 运行中，数据库副本）：
  - `GET /data-hub/save-files` → 5 个存档；
  - `POST /live-scan?save_file=...\hu kun-利兹联.fm` → `identity_status=verified`；
  - `GET /data-hub/status` → `save.recognized=true`，无“身份待确认”警告；
  - 任务进入 `importing` 阶段后终止（副本库，未重复全量导入）。
- 前端 `vue-tsc` + `vite build` 通过。

## 四、发布

- 版本：桌面端 `4.2.7`，安装包 `ScoutMind-FM27-Setup-x64.exe`（160.9 MB，未签名），
  SHA256 `0c3f2e9a612883d65bef9f108aa2983f6e20ebedb05ec6ebee1ea386764f3358`，
  已覆盖到 `C:\Users\hukun\Desktop\安装包`。
- 打包产物验证（4.2.7 后端 + 数据库副本，FM27 运行中）：
  `GET /data-hub/save-files` → 5 个存档；`POST /live-scan?save_file=...hu kun-利兹联.fm`
  → `identity_status=verified`；`GET /data-hub/status` → `save.recognized=true`，任务进入 `importing`。
- 未运行项：用户本机覆盖安装后的首次确认点击流程，需用户实际执行，未记为 PASS。
