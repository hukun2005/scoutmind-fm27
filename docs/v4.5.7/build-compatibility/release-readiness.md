# 发布就绪评估（V4.5.7 构建兼容性专项）

## 1. 总体结论

**PASS WITH LIMITATIONS**

- 代码、自动化测试、兼容配置一致性均通过。
- 真实 FM27 Build 26797085 已完成本机验收：识别、验证、登记、身份确认、同步、幂等全部通过。
- 仍未执行：关闭/重启游戏后的恢复、多存档切换（本机只有 1 个存档）、前端手工点击。
  这些明确标记为 `NOT_RUN`，不能包装成 PASS。

## 2. 验收对照

| 项目 | 状态 | 说明 |
|---|---|---|
| Build 26797085 识别 | 通过（自动化） | 构建号来源、规范化、格式错误均有测试 |
| 根因分析 | 完成 | `root-cause-analysis.md`，含调用链与证据 |
| 兼容性验证 | 完成（代码） | `validate-build` 真实读取；真实环境 `NOT_RUN` |
| 自动登记 | 完成 | 仅 `compatible + overlay_written` 才写登记表 |
| 存档身份 | 完成 | 解除兼容性阻断后可进入选择存档 → 确认身份 |
| 前端提示 | 完成 | 九种细分状态，不再统一“尚未登记” |
| 同步保护 | 完成 | 非 `COMPATIBLE` 一律 `can_sync=false` |
| 自动版本检测 | 完成 | 新构建 → `DETECTED` → 自动验证 |
| 多存档 | NOT_RUN | 沿用既有 `fm_save_id` 隔离；本机数据库只有 1 个存档，未实测切换 |
| 历史数据 | 通过 | 同步前后实例总数不变，第二次导入 created 0 / duplicates 0 |
| AI 学习 | 未改动 | 未验证构建不会触发导入 |
| CI | 本地相关套件通过 | 后端相关子集 123 passed、读取器全量、前端构建、配置检查通过；远端 GitHub Actions 未触发 |
| 真实 FM27 | PASS | Build 26797085 本机验证通过；证据见 `evidence/acceptance-summary.md` |

## 3. 关键改动

### 后端

- 新增 `backend/app/services/build_compatibility.py`：
  - 构建号规范化与错误分类。
  - 读取器 camelCase 报告归一化（修复“验证通过但未登记”）。
  - 九态兼容性判定。
  - 后台验证任务（去重、取消、超时、报告持久化）。
  - 仅验证通过时登记，且不覆盖更高等级记录。
- `backend/app/api/routes_datahub.py`：
  - `/data-hub/status` 增加 `compatibility_state`、`compatibility_detail`。
  - 新增 `GET /data-hub/compatibility/build`。
  - 新增 `POST/GET /data-hub/compatibility/validate`。
  - `can_sync` 改为按细分状态判定；旧 `compatibility` 三值语义保留。

### 读取器

- 新增 `Versioning/CompatibilityOverlay.cs`：运行期覆盖清单，原子写入，缓存失效。
- `VersionGate` / `CompatibilityRegistry` 合并运行期 verified 条目。
- `LayoutResolver` 支持覆盖清单与“按插件版本选候选布局”。
- `FMSuperScoutMemoryEngine.DiagnoseAsync` 新增候选布局重载。
- 新增 `ScoutMind.Reader/BuildValidator.cs` 与 `validate-build` 命令。
- `FmProcessLocator.ReadPlugin` 改为优先使用 `ProductVersion`（含 `+构建号`），与兼容清单一致。
- 验证必需集合限定为安全性 + 基础读取；转会与游戏日期标记 `inconclusive`，不宣称兼容。

### 前端

- 新增构建兼容性 API 客户端与类型。
- `DataView` 自动触发验证、轮询进度、按状态提示与按钮门控。
- 展示构建号、读取器版本、最后验证时间。

## 4. 发布前必须完成

1. ~~在真实 FM27 Build 26797085 上执行最小验收~~（已完成，见 `real-fm27-validation.md`）。
2. ~~归档 `validate-build --json` 与扫描导入结果~~（已归档到 `evidence/`）。
3. 补充关闭/重启游戏后的自动恢复验证。
4. 在有多个存档的环境中验证切换隔离。
5. 若任一验证失败，保持 `can_sync=false`，不要手工修改覆盖清单。

## 5. 回滚策略

- 删除 `<data_dir>/compatibility-overlay.json` 即可撤销本机自动登记。
- 删除 `reader_compatibility` 中对应 `build_id` 行即可撤销后端登记。
- 静态清单与业务数据不受影响。
