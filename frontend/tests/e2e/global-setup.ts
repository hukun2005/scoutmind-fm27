/**
 * Playwright readiness 检查（V4.4.6-02）。
 *
 * 目的：在第一个测试之前证明前端确实可服务，而不是只看到端口已监听。
 * - 任何情况下都校验 `/governance` 返回 200 且包含 `#app`（SPA fallback 正常）；
 * - 只有设置 `E2E_REQUIRE_BACKEND=1` 时才校验后端健康检查，因为当前 E2E 用例
 *   对所有 `/api/v1/**` 做了 route mock，属于 hermetic 测试，不应被未启动的后端阻塞。
 */
const FRONTEND = process.env.E2E_BASE_URL || 'http://127.0.0.1:5173'
const API_HEALTH = `${FRONTEND}/api/v1/health`

async function probe(url: string, attempts = 20, delayMs = 500) {
  let lastError = ''
  for (let attempt = 1; attempt <= attempts; attempt += 1) {
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(3000) })
      if (response.ok) return response
      lastError = `HTTP ${response.status}`
    } catch (error) {
      lastError = error instanceof Error ? error.message : String(error)
    }
    await new Promise((resolve) => setTimeout(resolve, delayMs))
  }
  throw new Error(`readiness 检查失败：${url} → ${lastError}`)
}

export default async function globalSetup() {
  const shell = await probe(`${FRONTEND}/governance`)
  const html = await shell.text()
  if (!html.includes('id="app"')) {
    throw new Error('readiness 检查失败：/governance 未返回包含 #app 的 SPA 入口')
  }

  if (process.env.E2E_REQUIRE_BACKEND === '1') {
    const health = await probe(API_HEALTH)
    const body = (await health.json()) as { product?: string }
    if (!body?.product) {
      throw new Error('readiness 检查失败：/api/v1/health 未返回 product 字段')
    }
  }
}
