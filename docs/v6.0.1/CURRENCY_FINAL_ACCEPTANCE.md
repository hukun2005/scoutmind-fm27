# V6.0.1 货币识别最终验收

- 验收时间：2026-12-06（本地）
- 环境：FM27 运行中（`fm.exe` PID 8500），当前存档 `hu kun-布莱顿.fm`
- 状态口径：PASS / PARTIAL / FAIL / BLOCKED / NOT_RUN

## 1. 真实偏好文件（只读）

目录：`C:\Users\hukun\AppData\Local\Sports Interactive\Football Manager 27\Preferences\version 6`

| 文件 | 内容 | 含义 |
| --- | --- | --- |
| `selected_currency.xml` | `value=7` | 显示货币索引 |
| `currency.xml` | `value=0` | 第二个货币索引（与 selected 冲突） |
| `last_saved_game.xml` | `.../games/hu kun-布莱顿.fm` | **本次已能确认归属当前存档** |
| `negative_currency_format.xml` | `value=0` | 负数金额格式，不是币种 |

## 2. 校准证据

| 证据 | 结论 |
| --- | --- |
| 2026-12-03 用户确认游戏内显示 EUR，同时索引 7，构建 `27.1.0+2505117` | 仅对该构建 VERIFIED |
| 2026-12-03 游戏内从 EUR 切到 GBP，索引 7 → 0 | 仅对该构建 VERIFIED |
| 当前存档构建 `27.1.1+2511875` | **没有 27.1.1 的游戏内确认证据** |
| `selected=7` 与 `currency=0` 同时存在 | 无法仅凭文件判定哪个索引决定显示币种 |

因此：`resolve_index(7, game_build="27.1.1+2511875")` 返回 `BUILD_MISMATCH`，`detected_iso=None`，产品保持 `UNKNOWN`。**没有把 index=7 直接当成 EUR。**

## 3. 行为验收

| 检查 | 状态 | 证据 |
| --- | --- | --- |
| 读取 index=7 | PASS | 偏好快照 `selected_currency_index=7` |
| 偏好与当前存档关联 | PASS | `last_saved_game` 指向布莱顿（此前为空的问题已消失） |
| 27.1.1 自动识别 | BLOCKED | 构建不匹配，无 27.1.1 校准；不猜测 |
| 未知保持 UNKNOWN | PASS | 真实同步 `currency.status=UNKNOWN`，未做换算 |
| 原始金额不变 | PASS | `fee_raw` 保留；`normalize_save_amounts` 仅在有币种时执行 |
| 手动切换显示币种 | PASS | Playwright `v4.2.5-currency.spec.ts` 2/2；刷新后保留 |
| 全局金额刷新 | PASS | 前端统一 `displayCurrency` 修订号驱动；测试覆盖换算与 UNKNOWN/0 不篡改 |
| 用户声明存档货币 | NOT_RUN | 后端 `declare_save_currency()` 路径存在，未在 UI 实测 |

## 4. 新增回归测试

`backend/tests/test_v456_currency_calibration.py::test_fm27_1_1_save_does_not_inherit_27_1_0_currency_mapping`

- 使用真实 27.1.1 构建串与布莱顿 `last_saved_game`；
- 断言索引 7、currency 0 均被读到；
- 断言 `detected_iso=None`、`BUILD_MISMATCH`、状态 `UNRESOLVED`。

结果：通过。

## 5. 对金额学习的影响（必须明示）

- 币种 UNKNOWN 时，学习事件金额保持 NULL，俱乐部画像金额比值不可用；
- 逐球员报价调整会明确回退，不生成倍数；
- 手动切换只改变显示换算，不改变存档币种，也不补写历史学习金额。

## 6. 结论

- 货币自动识别：**BLOCKED**（27.1.1 无真实校准，且两个索引冲突）。
- 产品行为：**PASS**（保持 UNKNOWN，不猜测、不换算、原始金额不变）。
- 这不是伪造风险，而是必须在发布说明中声明的限制。
