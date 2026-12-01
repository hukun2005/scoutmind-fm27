# V4.4.6-02 CI 根因修复、自动合并基础设施与验收记录

日期：2026-12-01  
仓库：`hukun2005/scoutmind-fm27`

## 1. GitHub 状态审计（实时读取）

| 项目 | 结果 |
| --- | --- |
| 基线 main SHA | `7f79b7897a75279ad0add20a50fbf9e3a3f264e8` |
| PR #51 | OPEN → 7 项检查全部通过 → Squash 合并为 `a6e8480440dc4196a8e320b9dbc9575f7f277d27` |
| PR #51 Head SHA | `1f2cff65b294a8c88d04032343d766f74abf8187` |
| PR #51 Base SHA | `7f79b7897a75279ad0add20a50fbf9e3a3f264e8` |
| 其他开放 PR | 无 |
| 冲突 | `mergeable=MERGEABLE`、`mergeStateStatus=CLEAN`（合并前） |
| 其他 Agent 修改同文件 | 未发现（仅本工作区修改） |

CI Run `46677763676`（PR #51 最新 Head）：

- Upload / identity / agent isolation：pass
- Backend（pytest + migrations）：pass（38m26s）
- .NET readers and agent：pass
- Frontend（typecheck + build）：pass
- PostgreSQL migration compatibility：pass
- Playwright（governance）：pass（第二次运行）
- Quality Gate (required)：pass

## 2. Playwright `governance.spec.ts:42` 根因

### 现象

- 首次 CI：157 passed、1 failed，`/governance` 5 秒内找不到「数据治理中心」；
  同时 Vite 代理出现 `127.0.0.1:8000 ECONNREFUSED`。
- 第二次 CI：同一提交通过（5m21s）。因此不能以「重跑通过」结案。

### 取证

- 失败 Step：`Run Playwright`（job `142713599809`），错误为
  `getByRole('heading', { name: '数据治理中心' })` 5s 超时；
- 该页面标题由 `PageHeader` 在挂载时同步渲染，不依赖 API；
  标题不出现说明 SPA 首次挂载被 Vite 冷启动阻塞/整页重载打断；
- 代码中已有 `optimizeDeps.include` 修复历史（注释记录了同类问题），
  说明根因是 dev server 按需转换，而非业务代码；
- 本地同一提交全量 E2E：158/158 通过；第二次 CI 也通过。

### 修复（不删测试、不放大断言超时）

1. `frontend/vite.config.ts` 增加 `server.warmup.clientFiles`：启动时预转换
   `main.ts / App.vue / router / views / components / stores`，消除首个导航的按需编译。
2. `frontend/tests/e2e/global-setup.ts`：真正的 readiness 检查，确认 `/governance`
   返回包含 `#app` 的 HTML；设置 `E2E_REQUIRE_BACKEND=1` 时再通过 Vite 代理校验
   `/api/v1/health`（E2E 默认对全部 `/api/v1/**` 做 route mock，是 hermetic 测试，
   不应被未启动的后端阻塞）。
3. `frontend/playwright.config.ts`：`webServer.url` 指向 `/governance`，启动超时与
   测试断言超时分离；仍然 `workers: 1` 串行。
4. `unresolved.spec.ts` 两处 `getByText('加载失败')` 改为 `{ exact: true }`：
   严格模式会同时匹配「元信息加载失败」，属于潜在测试缺陷，断言强度不变。

### 稳定性验证

- `governance.spec.ts --repeat-each=5`：10 passed；
- 全量 E2E：158 passed（两次）；
- CI：新 SHA 上的 Playwright job 通过。

## 3. CI 失败分层与取证机制

新增 `scripts/ci/triage.py`：

- 状态归一：`NOT_STARTED / QUEUED / IN_PROGRESS / SUCCESS / FAILURE / CANCELLED /
  TIMED_OUT / ACTION_REQUIRED / SKIPPED / UNKNOWN`；
- 失败分类：`CODE_DEFECT / TEST_DEFECT / ENVIRONMENT / INFRASTRUCTURE / DEPENDENCY /
  MIGRATION / INTEGRATION / FLAKY_TEST / UNKNOWN`；
- 输出 run / job / step / 日志末尾 / Head SHA，支持 Markdown 与 JSON；
- `--selftest` 已接入 CI，防止取证件本身失效；
- 只取证与分类，不自动重跑、不修改工作流、不绕过门禁。

```bash
python scripts/ci/triage.py <run_id>
python scripts/ci/triage.py <run_id> --json
```

## 4. 自动合并 / 分支保护状态

2026-12-02 已使用具备 `repo` scope 的用户令牌完成配置：

| 能力 | 状态 | 证据 |
| --- | --- | --- |
| Repository `allow_auto_merge` | **已启用** | `PATCH /repos/...` → `allow_auto_merge=true` |
| Branch Protection | **已启用（Ruleset）** | Ruleset `main-protection`，id `28502811`，`enforcement=active` |
| Required check | `Quality Gate (required)` | 最新 main 的 check-run 名称逐字匹配且为 success |
| Require up to date | **已启用** | `strict_required_status_checks_policy=true` |
| 禁止强推 / 删除 main | **已启用** | `non_fast_forward` + `deletion` 规则 |
| 必须通过 PR | **已启用** | `pull_request` 规则（0 个强制批准，保留阻断性讨论） |
| Merge Queue | 未启用 | GraphQL `mergeQueue(branch:"main")` → `null`（本仓库非组织仓库队列） |
| 允许合并方式 | squash / merge / rebase | Ruleset `allowed_merge_methods` |

配置命令（可复现）：

```bash
# 1. 开启 Auto Merge（需要 Administration 权限）
gh api --method PATCH repos/hukun2005/scoutmind-fm27 -f allow_auto_merge=true

# 2. 创建 main 规则集
gh api --method POST repos/hukun2005/scoutmind-fm27/rulesets \
  --input scripts/ci/ruleset-main.json
```

> 说明：GitHub 对个人仓库不提供 Merge Queue，因此合并流程为「PR + 最新 Head SHA
> 通过 `Quality Gate (required)` + 分支与 main 同步 → Auto Merge / Merge API」。
> 不使用旧 SHA 结果、不伪造批准、不绕过检查。

## 5. 验收状态

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| PR #51 代码审查 | **VERIFIED** | Diff 17 文件、1759+ 行；本地全量单测通过 |
| PR #51 合并 | **VERIFIED** | Squash 合并为 `a6e8480` |
| Playwright 冷启动根因 | **TESTED** | warmup + readiness，全量 158 passed，CI 通过 |
| CI 失败分层工具 | **TESTED** | `--selftest` 接入 CI |
| Auto Merge / Branch Protection | **VERIFIED（API）** | Auto Merge 已开启；Ruleset `main-protection` 生效 |
| 合并后 main 健康检查 | **VERIFIED** | main `265f882` 的 CI run `46700254055` 为 success |
| Deal Table / Save Parser / OCR | **BLOCKED / NOT_IMPLEMENTED** | 见 `docs/v4.4.6/V446_CORE_INTEGRITY.md` |
| 真实 FM27 验收 | **NOT_VERIFIED** | 无游戏与存档环境 |
