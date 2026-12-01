import { defineConfig, devices } from '@playwright/test'

/**
 * E2E 根因修复（V4.4.6-02）：
 *
 * 1. 继续使用 Vite dev server，因为部分用例依赖源码路径（如动态 import `/src/utils/currency.ts`）。
 *    冷启动竞态改由 `vite.config.ts` 的 `server.warmup` 消除：启动时预转换全部视图/组件，
 *    避免首个导航触发按需编译与依赖重载。
 * 2. `globalSetup` 做真正的 readiness：确认 SPA 入口返回包含 `#app` 的 HTML；
 *    设置 `E2E_REQUIRE_BACKEND=1` 时额外通过 Vite 代理校验 `/api/v1/health`。
 * 3. 串行执行，避免同一 dev server 上的转换争抢。
 */
export default defineConfig({
  testDir: './tests/e2e',
  timeout: 30_000,
  fullyParallel: false,
  retries: 0,
  workers: 1,
  reporter: [['list']],
  globalSetup: './tests/e2e/global-setup.ts',
  use: {
    baseURL: 'http://127.0.0.1:5173',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  webServer: {
    command: 'npm run dev -- --host 127.0.0.1 --port 5173 --strictPort',
    url: 'http://127.0.0.1:5173/governance',
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
})
