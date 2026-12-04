# 测试报告（V4.5.7 构建兼容性专项）

## 1. 自动化测试

| 套件 | 命令 | 结果 |
|---|---|---|
| 后端数据中心（既有） | `pytest backend/tests/test_datahub_api.py -q` | 9 passed |
| 后端构建兼容性（新增） | `pytest backend/tests/test_v457_build_compatibility.py -q` | 23 passed |
| 后端相关子集 | 12 个测试文件（数据中心 / 身份 / 安全 / 本次新增） | 123 passed |
| 读取器引擎自测 | `dotnet run -c Release`（`ScoutMind.FMReader.Tests`） | PASS 378 · FAIL 0 |
| 读取器 CLI 自测 | `dotnet run -c Release`（`ScoutMind.Reader.Tests`） | 63 / 63 通过 |
| 兼容配置一致性 | `ScoutMind.FMReader.Diag configcheck` | `consistent: true`，issues 为空 |
| 前端类型检查 + 构建 | `npm run build` | 通过 |

## 2. 新增覆盖点

### 构建号

- `26797085` 正常识别。
- 已知构建（`26620374`）保持 `supported`。
- 未知构建（`99999999`）保持阻断并给出 `DETECTED` 细分状态。
- 空构建号 → `UNKNOWN` + `parse_error=empty`。
- 引擎版本 `6000.3.18.9883062` → `UNKNOWN` + `parse_error=format`。
- 前导零、空格、`build-` 前缀规范化。
- 读取器 CLI `--build` 拒绝带点版本号与过短值。

### 兼容性登记

- 未登记构建 → `DETECTED`，不再显示“尚未登记”。
- 候选记录 → `PENDING_VALIDATION`。
- verified 记录 → `COMPATIBLE`。
- 报告 verdict 映射：`incompatible` / `partially_compatible` / `validation_failed` / `blocked`。
- 同一构建验证任务去重。
- 覆盖清单：verified 条目同时影响闸门、注册表、布局解析；candidate 条目不放行。
- 覆盖清单合并进 `CompatibilityService`（`compatibility list` 能看到自动验证的构建），
  确保后续 `status` / `scan` 不会因为静态清单而再次拒绝。
- 后端启动 `scan` 子进程时设置 `SCOUTMIND_COMPAT_OVERLAY`，与 `validate-build` 使用同一路径。

### 存档身份

- 无构建号不复用“已验证”结论。
- 兼容性阻断时 `can_sync=false`，不会进入错误的身份登记流程。
- 身份流程本身沿用既有 `save-identity` 与指纹机制，本次未修改其算法。

### 同步安全

- `DETECTED` / `PENDING_VALIDATION` / `VALIDATING` / `INCOMPATIBLE` 均 `can_sync=false`。
- verified 构建 `can_sync=true`。
- 无构建号保持旧行为。
- 验证失败只写报告文件，不触碰业务表。

## 3. 后端相关子集结果

执行（构建机 venv `.build-venv`）：

```
pytest backend/tests/test_datahub_api.py \
       backend/tests/test_datahub_engine.py \
       backend/tests/test_datahub_detection.py \
       backend/tests/test_datahub_repair.py \
       backend/tests/test_v425_live_scan.py \
       backend/tests/test_save_identity_api.py \
       backend/tests/test_identity_switch_regression.py \
       backend/tests/test_unified_import_identity.py \
       backend/tests/test_p1_security.py \
       backend/tests/test_v457_build_compatibility.py \
       backend/tests/test_v457_release_hardening.py \
       backend/tests/test_saves_resolve.py -q
```

结果：**123 passed，0 failed**。

说明：后端全量套件约 160 个文件，构建机单次运行时间过长，本地未执行完整套件；
推送分支后由 GitHub Actions 执行全量。新增测试不会跳过、不会降低既有断言。

## 4. 真实环境验收（2026-12-04）

| 项目 | 结果 |
|---|---|
| 真实 Build 26797085 识别 | PASS |
| `validate-build` 真实验证 | PASS：compatible，96 球员 / 71 俱乐部 / 50 偏移一致 |
| 自动登记 | PASS：覆盖清单 + 数据库各 1 条 verified |
| 存档身份确认 | PASS：`identity_status=verified` |
| 首次同步 | PASS：players 57,066 / clubs 44 / duplicates 0 |
| 第二次同步（幂等） | PASS：created 0 / duplicates 0，实例总数不变 |
| 关闭/重启游戏 | NOT_RUN |
| 多存档切换 | NOT_RUN（本机只有 1 个存档） |
| 前端手工点击 | NOT_RUN（接口链路与前端构建已通过） |

证据：`evidence/validate-build-26797085.json`、`evidence/live-scan-second-run-26797085.json`、
`evidence/acceptance-summary.md`。

## 5. 未执行

| 项目 | 原因 |
|---|---|
| 关闭/重启游戏后的自动恢复 | 验收期间游戏保持运行 |
| 多存档切换隔离 | 本机数据库只有 1 个存档 |
| Playwright E2E（真实游戏链路） | 依赖真实读取器与游戏 |

## 5. 回归风险

- 仅新增接口与状态字段；既有 `compatibility` 三值语义保留。
- 既有断言 `26620374 → supported`、`99999999 → unsupported`、无构建号 `unknown` 全部保持。
- 读取器静态清单未修改；自动结论只写入运行期覆盖文件。
