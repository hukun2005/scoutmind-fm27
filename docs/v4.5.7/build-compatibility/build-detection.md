# FM27 构建号识别（V4.5.7）

## 1. 构建号是什么

- 兼容性判断的唯一主键是 **Steam 构建号**（`appmanifest_4530370.acf` 的 `buildid`），例如 `26797085`。
- `fm.exe` 的文件版本（例如 `6000.3.18.9883062`）是引擎版本，**不是**构建号，禁止参与兼容性匹配。
- `game_plugin.dll` 的产品版本（例如 `27.1.0+2505117`）用于同构建内的插件一致性校验，不替代构建号。

## 2. 识别来源与优先级

| 来源 | 实现 | 用途 |
|---|---|---|
| 运行中的 `fm.exe` 进程 → 安装目录 → `appmanifest` | `backend/app/datahub/game_detection.py::detect_game` / `steam_build_id` | 状态面板与自动验证的首选来源 |
| 读取器进程检测 | `GameBuildDetector` + `SteamBuildResolver` | `validate-build` / `scan` 的真实来源 |
| 最近一次存档身份记录 | `save_identities.game_build` | 游戏未运行时的回退值，只用于展示 |

多个来源不一致时：以后端检测值为准触发验证，读取器在 `validate-build` 内再次校验；
`build_mismatch` 会直接判定 `validation_failed`，不会在错误构建上写入登记。

## 3. 规范化规则

`backend/app/services/build_compatibility.py::normalize_build`

- 允许前后空格，允许 `build-` / `build_` / `build:` / `buildid=` 前缀。
- 主体必须是 **6–12 位纯数字**。
- 去掉前导零（`0026797085 → 26797085`）。
- 原始值保留在 `raw_build`，便于追溯。
- 不符合规则返回错误码：
  - `empty`：没有值。
  - `format`：不是纯数字构建号（例如 `27.1.0`、`6000.3.18.9883062`）。

读取器侧 `CliCommandParser` 对 `--build` 做同样的 6–12 位纯数字校验，非法值直接以 64 退出。

## 4. 不允许的行为

- 不允许把未知构建映射到“最近的已知版本”。
- 不允许因为插件主次版本相同就直接判定兼容（主次版本只用于选择**候选布局**）。
- 不允许把可执行文件版本、游戏展示版本当成构建号。
- 不允许在构建号缺失时回答“不支持”——缺失是 `UNKNOWN`，不是 `INCOMPATIBLE`。

## 5. 状态映射

| 输入 | 状态 | 是否允许同步 |
|---|---|---|
| 无构建号 | `UNKNOWN` | 保持旧行为（由存档身份决定） |
| 格式错误 | `UNKNOWN` + `parse_error=format` | 否 |
| 已识别、无登记、无报告 | `DETECTED` | 否，自动触发验证 |
| 验证进行中 | `VALIDATING` | 否 |
| 登记表 verified | `COMPATIBLE` | 是 |

## 6. 构建号变化检测

- `/data-hub/status` 每次轮询都会重新读取 `detect_game()`（10 秒缓存）。
- 构建号变化后，旧的验证结论不会自动套用：`describe` 以构建号为键查询登记表与验证报告。
- 前端按构建号去重触发验证（`requestedValidationBuild`），同一构建不会重复创建任务。

## 7. 后续 FM27 更新的行为

1. 新构建首次出现 → `DETECTED`。
2. 前端自动调用验证接口。
3. 读取器按插件版本选择候选布局并重跑结构探测。
4. 通过 → 写入覆盖清单 + 后端登记；不通过 → 保持阻断并给出原因。
5. 用户无需手动改任何配置文件。
