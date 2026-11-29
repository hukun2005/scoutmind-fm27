# V4.2.1 P2 — 数据治理页面请求稳定性

## 1. 根因

`frontend/src/api/client.ts` 把所有「没有 HTTP 响应」的错误都归一化为 `network_error`：

- 调用方主动取消（axios `ERR_CANCELED`）；
- 请求超时（`ECONNABORTED` / `ETIMEDOUT`，默认 20s）；
- 真正的连接失败。

`ErrorState.vue` 又对 `network_error` 追加「请先启动后端：uvicorn …」，`App.vue` 在 bootstrap 失败时把标题改成「无法连接后端」。于是任何一次慢请求超时或页面切换触发的取消，都会显示成「后端离线」。

同时 `GovernanceView.vue` 没有任何请求取消或版本守卫：快速切换筛选、翻页或存档时，旧响应可能覆盖新结果；概览失败只有一条 toast，没有可重试的错误区块。

## 2. 修改

### 2.1 错误归一化（`api/client.ts`）

| 情况 | 新 code | 界面语义 |
| --- | --- | --- |
| 调用方 `AbortController.abort()` | `request_canceled` | 静默，不提示离线 |
| axios 超时 | `timeout` | 「请求超时：后端仍在计算或数据量较大，请稍后重试。」 |
| 无法建立连接 | `network_error` | 保留「请先启动后端」提示 |

新增 `ApiError.isCanceled` 与 `ApiError.isTimeout`；`isNetworkError` 仍然只匹配真正的连接失败。

### 2.2 错误展示（`components/ErrorState.vue`）

- 只有 `isNetworkError` 才追加启动后端提示；
- `isTimeout` 追加「后端可能仍在计算：请稍后重试，或先缩小筛选范围」；
- `isCanceled` 追加「请求已取消…不代表后端离线」。

### 2.3 请求生命周期（`views/GovernanceView.vue`）

- 概览、可信度、队列、详情各持有 `AbortController` + 递增请求 ID；
- 新请求先中止旧请求；即使中止晚于响应，旧 `requestId` 的响应也会被丢弃；
- `AbortError` 不进入 `ElMessage`，不写入 `queueError`；
- 详情与历史改为并行加载；
- 概览失败新增独立 `ErrorState` 区块与重试，队列失败仍只影响表格，互不拖垮；
- 组件卸载时中止全部请求；
- 存档切换时清空详情并重新加载。

### 2.4 其它

- `api/governance.ts` 四个只读接口支持可选 `{ signal }`，HTTP 契约不变；
- `App.vue` 的 bootstrap 失败文案由错误类型决定：超时不再显示「无法连接后端」。

## 3. 验证

新增 `frontend/tests/e2e/v4.21-stability.spec.ts`（3/3 PASS）：

1. 首个队列请求延迟 1.5s，用户切换筛选后旧请求被取消；断言新结果保留、旧结果不覆盖、无「无法连接后端」与「请先启动后端」。
2. 概览返回 500 时只显示「治理概览加载失败」与重试，队列仍渲染，不出现全局离线提示。
3. 页面离开时中止未完成请求，2 秒后仍无离线提示。

回归：`governance.spec.ts` 与 `v4.2-states.spec.ts` 全通过；`npm run build` 通过。

## 4. 未覆盖与说明

- 浏览器端无法在不等待 20s 的情况下触发 axios 超时，`timeout` 分支由代码路径与 `npm run build` 保证，未写 E2E；验收脚本会在真实慢接口上体现。
- `ErrorState` 仍保留规范化的错误码文本（V4.2 既有可诊断性契约与测试）；治理页 toast 只展示后端安全文案，不展示 SQL、堆栈或原始内部错误。
- 存档切换的前端旧响应隔离由 `GovernanceView` 的版本守卫实现，E2E 目前覆盖「筛选切换」；跨存档切换的端到端断言列入明早真实双存档验收。
