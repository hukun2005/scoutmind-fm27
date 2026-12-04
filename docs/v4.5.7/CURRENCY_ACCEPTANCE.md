# V4.5.7 货币系统发布验收

- 真实构建：`27.1.0+2505117`
- 真实偏好目录：`%LOCALAPPDATA%\Sports Interactive\Football Manager 27\Preferences\version 6\`
- 验证日期：2026-12-03

## 一、索引 → ISO 校准（只认可真实证据）

| 索引 | ISO | 证据 | 级别 | 适用构建 |
| --- | --- | --- | --- | --- |
| 7 | EUR | 用户确认游戏显示欧元 + 偏好文件索引 7 | `VERIFIED_MAPPING` | 27.1.0+2505117 |
| 0 | GBP | 游戏内 7→0 切换 + 文件监测 + 用户确认 | `VERIFIED_MAPPING` | 27.1.0+2505117 |

- 当前真实偏好文件为索引 **0**，只读检查结果：`detected=GBP`。
- 除 0/7 外，其他索引没有真实证据，一律保持 `UNKNOWN`，不做任何换算。
- 构建未知 → `BUILD_UNKNOWN`；构建不匹配 → `BUILD_MISMATCH`；均不自动应用。
- 校准写入 `currency_index_calibrations`，按 (game_build, index) 唯一；重启后仍有效。

## 二、货币模式（V4.5.7 最终修复）

产品只保留两个清晰模式，存储于 `currency_display_preferences.mode`：

| 模式 | 默认 | 行为 |
| --- | --- | --- |
| `follow_fm27` | 是 | 跟随 FM27：检测到游戏内货币变化后覆盖全局显示币种；**旧的 `source=user` 不再永久阻止自动同步** |
| `independent` | 否 | 独立显示：用户明确选择后才启用，自动同步不覆盖，不改原始币种/金额 |

切换与同步规则：

1. 新增迁移 `a7c9e1f3b5d7`，为已有用户补 `mode='follow_fm27'`，不改写已有显示币种。
2. `sync_display_currency_from_save` 在跟随模式下直接覆盖，写入
   `source='save_detection'`；独立模式下返回 `USER_DISPLAY_OVERRIDE` 并保持原值。
3. `PUT /api/v1/currency/preference` 接受 `mode`；切回 `follow_fm27` 时后端立即
   重新读取游戏当前货币并同步，不需要用户逐页重选。
4. 设置页模式切换后，`setDisplayCurrency` 同步本地所有页面。

## 三、统一货币状态字段

`/api/v1/currency/fm27-preferences`、`/currency/config`、`/currency/preference`
与后台同步结果统一返回以下之一：

- `FM27_DETECTED`：构建匹配 + VERIFIED 校准，已采用游戏货币；
- `USER_DISPLAY_OVERRIDE`：独立显示模式，用户选择优先；
- `UNRESOLVED`：索引未校准或无证据，不猜测；
- `BUILD_MISMATCH`：校准只适用于其他构建，不跨版本外推；
- `PREFERENCE_UNAVAILABLE`：偏好文件缺失/不可读。

设置页构建号由后端从**当前活动存档**自动读取（`build_source=active_save`），
前端不再传入或猜测 `game_build`。

## 四、原始金额保护（代码行为）

- 自动识别只写 `save_currency_profiles` 与显示偏好，不修改 `transfer_history` 的
  原始金额、原始币种或历史汇率。
- 显示币种切换不触发重新导入、不触发全量 AI 学习。
- 历史汇率按交易日取“当日或更早”的快照，绝不使用今日汇率回填。
- 未知币种不参与跨币种比较；`converted_amount` 返回 `null`。
- 回归测试 `test_original_transfer_amount_unchanged` 断言原始金额/币种保持不变。

## 五、自动化测试（18 项，全部 PASS）

| 场景 | 结果 |
| --- | --- |
| 默认模式跟随 FM27 | PASS |
| FM27 默认货币自动识别 | PASS |
| 游戏内 EUR→GBP | PASS |
| 游戏内 GBP→EUR | PASS |
| 独立显示模式不被覆盖 | PASS |
| 退出独立模式立即重读 | PASS |
| 未知索引不猜测 | PASS |
| 构建不匹配 | PASS |
| 偏好文件损坏保留最近有效值 | PASS |
| 文件暂时不可读取保留最近有效值 | PASS |
| 游戏关闭后重新打开 | PASS |
| 多存档切换隔离 | PASS |
| 应用重启后恢复持久化偏好 | PASS |
| 后台同步期间切换货币 | PASS |
| 原始交易金额保持不变 | PASS |
| 旧 `source=user` 不阻止跟随模式 | PASS |
| 设置页从活动存档自动取构建 | PASS |
| 模式切换 API 立即同步 | PASS |

测试文件：`backend/tests/test_v457_currency_mode.py`（临时目录 + 临时数据库，
不读取、不修改真实存档）。

## 六、真实数据端到端复核（2026-12-04）

在真实存档的**数据库副本**上执行迁移 `a7c9e1f3b5d7`，并启动本地服务实测：

| 请求 | 结果 |
| --- | --- |
| 迁移后 `alembic_version` | `a7c9e1f3b5d7` |
| `currency_display_preferences` 列 | 含 `source`、`mode` |
| 账本保留 | 11,779 条（无丢失） |
| `GET /currency/fm27-preferences` | `build=27.1.0+2505117`、`build_source=active_save`、`mode=follow_fm27`、`status=FM27_DETECTED`、`detected=GBP`、`index=0` |
| `PUT /currency/preference {"mode":"independent"}` | `mode=independent`、`status=USER_DISPLAY_OVERRIDE`、`display=EUR` |
| `PUT /currency/preference {"mode":"follow_fm27"}` | `mode=follow_fm27`、`status=FM27_DETECTED`、`display=GBP` |

真实存档本身只读，未被修改；测试只使用数据库副本。

## 七、状态判定

| 项目 | 状态 |
| --- | --- |
| 索引 0/7 真实校准 | VERIFIED |
| 其他索引 | UNKNOWN（有保护，不展示错误金额） |
| 默认跟随 FM27 / 游戏内切换同步 | VERIFIED（后端 18 项测试） |
| 独立显示模式 | VERIFIED（仅用户主动启用） |
| 设置页构建识别 | VERIFIED（后端自动取活动存档构建） |
| 多页面同时刷新（浏览器） | PARTIALLY_VERIFIED（Playwright 见 TEST_REPORT） |
| 真实存档只读 | VERIFIED |
| 游戏内界面复核（租借月费等） | NOT_RUN（需用户本机操作） |
