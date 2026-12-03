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

## 二、全局货币同步（V4.5.7 修复）

V4.5.6 只更新“存档币种”，不会更新全局显示币种，用户在游戏内切换货币后
仍需在 ScoutMind 每个页面手动选择。V4.5.7 已修复：

1. 新增 `currency_display_preferences.source`：
   - `default`：系统默认（EUR）；
   - `user`：用户显式选择，自动同步**不得覆盖**；
   - `save_detection`：由 FM27 游戏内货币自动同步。
2. `apply_to_save` 在识别成功后调用 `sync_display_currency_from_save`，
   把已验证的存档币种同步为全局显示币种。
3. 用户显式选择显示币种后（`source=user`），后续自动识别只记录、不覆盖。
4. 迁移 `e9d8c7b6a5f4` 为已有用户补 `source='default'`，不改写原显示币种。

## 三、原始金额保护（代码行为）

- 自动识别只写 `save_currency_profiles` 与显示偏好，不修改 `transfer_history` 的
  原始金额、原始币种或历史汇率。
- 显示币种切换不触发重新导入、不触发全量 AI 学习。
- 历史汇率按交易日取“当日或更早”的快照，绝不使用今日汇率回填。
- 未知币种不参与跨币种比较；`converted_amount` 返回 `null`。

## 四、自动化测试

| 场景 | 结果 | 测试 |
| --- | --- | --- |
| 7→0→7 连续切换 | PASS | `test_in_game_switch_syncs_global_display_currency` |
| 用户显式显示币种不被覆盖 | PASS | `test_user_display_choice_is_not_overridden` |
| 多存档 A/B 隔离 | PASS | `test_currency_preference_is_isolated_between_saves` |
| 未知索引不猜测 | PASS | `test_uncalibrated_index_never_guessed` |
| 构建不匹配 | PASS | `test_builtin_calibration_requires_matching_build` |
| 偏好文件损坏/缺失保留最近有效值 | PASS | `test_monitor_detects_change_and_keeps_last_valid` |
| 用户显式声明存档币种不被覆盖 | PASS | `test_apply_does_not_override_user_declared_currency` |
| 应用重启后状态恢复 | PASS（数据库持久化 + 重新读取） | 迁移/偏好测试 |

所有测试使用临时目录与临时数据库，不读取或修改真实存档。

## 五、状态判定

| 项目 | 状态 |
| --- | --- |
| 索引 0/7 真实校准 | VERIFIED |
| 其他索引 | UNKNOWN（有保护，不展示错误金额） |
| 游戏内切换自动同步（后端） | VERIFIED |
| 多页面同时刷新（浏览器） | PARTIALLY_VERIFIED（Playwright 见 TEST_REPORT） |
| 真实存档只读 | VERIFIED |
| 游戏内界面复核（租借月费等） | NOT_RUN（需用户本机操作） |
