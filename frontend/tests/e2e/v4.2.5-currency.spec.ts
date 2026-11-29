import { test, expect, type Page } from '@playwright/test'

/**
 * V4.2.5 全局货币显示：
 * - 原始金额（EUR）按用户币种换算，切换币种立即生效；
 * - NULL 保持未知、0 保持 0，不虚构汇率；
 * - 设置写入 localStorage，刷新后仍然保留。
 */

const meta = {
  product: 'ScoutMind',
  version: '4.2.8',
  demo_mode: false,
  auth_required: false,
  active_save_id: 1,
  saves: [
    {
      id: 1,
      name: '测试存档',
      game_version: '27.1',
      game_build: '26620374',
      created_at: '2026-11-01T00:00:00Z',
      is_active: true,
      player_count: 60,
      snapshot_count: 120,
      transfer_count: 0,
      last_import_at: '2026-11-26T10:00:00Z',
    },
  ],
  data_sources: [],
  capabilities: { live_reader: true, save_parser: true, agent_llm: false, watchlist: true, transfer_intelligence: true },
  warnings: [],
}

const dataHub = {
  game: { detected: true, running: true, version: '27.1', compatibility: 'supported', compatibility_message: null, build: '26620374' },
  save: { id: 1, name: '测试存档', recognized: true, can_sync: true, message: null },
  records: { players: 60, snapshots: 120, transfers: 0, clubs: 20 },
  capabilities: { live_reader: true, save_parser: true, agent_llm: false, watchlist: true, transfer_intelligence: true },
  data_sources: [],
  warnings: [],
}

async function mockShell(page: Page): Promise<void> {
  await page.route('**/api/v1/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path.endsWith('/meta/bootstrap')) return route.fulfill({ json: meta })
    if (path.endsWith('/health')) return route.fulfill({ json: { status: 'ok', version: '4.2.8', database: 'sqlite' } })
    if (path.endsWith('/data-hub/status')) return route.fulfill({ json: dataHub })
    return route.fulfill({ json: {} })
  })
}

test('金额按显示币种换算，未知与零值不被篡改', async ({ page }) => {
  await mockShell(page)
  await page.goto('/')

  const result = await page.evaluate(async () => {
    const mod = await import('/src/utils/currency.ts')
    mod.setDisplayCurrency('CNY')
    const cny = mod.formatDisplayMoney(50_000_000)
    const cnyExact = mod.formatDisplayMoneyExact(50_000_000)
    mod.setDisplayCurrency('GBP')
    const gbp = mod.formatDisplayMoney(50_000_000)
    const zero = mod.formatDisplayMoney(0)
    const unknown = mod.formatDisplayMoney(null)
    return { cny, cnyExact, gbp, zero, unknown }
  })

  expect(result.cny).toBe('¥3.65 亿')
  expect(result.cnyExact).toBe('¥365,127,350')
  expect(result.gbp).toBe('£4177 万')
  expect(result.zero).toBe('£0')
  expect(result.unknown).toBe('—')
})

test('货币选择在刷新后保留', async ({ page }) => {
  await mockShell(page)
  await page.goto('/settings')
  await page.evaluate(() => window.localStorage.removeItem('scoutmind.currency.settings'))
  await page.reload()

  await expect(page.getByText('货币与汇率')).toBeVisible()
  await page.locator('[data-testid="currency-select"]').click()
  await page.getByRole('option', { name: 'CNY ¥ — 人民币' }).click()

  const stored = await page.evaluate(() => window.localStorage.getItem('scoutmind.currency.settings'))
  expect(stored).toContain('"code":"CNY"')

  await page.reload()
  await expect(page.locator('[data-testid="currency-select"]')).toContainText('CNY')
})
