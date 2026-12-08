import { test, expect, type Page, type Route } from '@playwright/test'

/**
 * V4.2 P6 转会情报契约：类型分布、待完成与未知金额口径、成交明细排序。
 */

const meta = {
  product: 'ScoutMind',
  version: '4.2.0',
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
      transfer_count: 4,
      last_import_at: '2026-11-26T10:00:00Z',
    },
  ],
  data_sources: [],
  capabilities: { live_reader: true, save_parser: true, agent_llm: false, watchlist: true, transfer_intelligence: true },
  warnings: [],
}

const transfer = (
  id: number,
  playerName: string,
  type: string | null,
  status: string | null,
  fee: number | null,
  date: string,
  fromClub: string,
  toClub: string,
) => ({
  id,
  player_instance_id: id,
  player_name: playerName,
  from_club: fromClub,
  to_club: toClub,
  transfer_type: type,
  status,
  transfer_date: date,
  base_fee: fee,
  fee_paid: fee,
  addons_potential: fee === null ? null : 1_000_000,
  effective_fee: fee,
  currency: 'EUR',
  player_age_at_transfer: 24,
  player_ca_at_transfer: 140,
  player_pa_at_transfer: 150,
  contract_remaining_months: 24,
  season: '2025/26',
  source: 'save_parser',
  confidence: 0.9,
  fee_components: null,
})

const listResponse = {
  items: [
    transfer(1, 'Marco Rossi', 'permanent', 'completed', 50_000_000, '2026-07-01', 'Rivals FC', 'Northbridge United'),
    transfer(2, 'Ivan Petrov', 'loan', 'completed', 2_000_000, '2026-01-15', 'Far Town', 'Northbridge United'),
    transfer(3, 'Noah Grant', 'free', 'completed', null, '2026-08-01', 'Free Agents', 'Northbridge United'),
    transfer(4, 'Luis Moreno', 'permanent', 'pending', 30_000_000, '2026-09-01', 'Northbridge United', 'Capital City'),
  ],
  total: 4,
  coverage: { fee: 0.75, contract: 1 },
}

const stats = {
  sample_size: 3,
  currency: 'EUR',
  median: 2_000_000,
  p25: 2_000_000,
  p75: 50_000_000,
  mean: 26_000_000,
  min: 2_000_000,
  max: 50_000_000,
  distribution: [],
  filters: {},
  coverage: { fee: 0.75 },
  algorithm_version: 'transfer-test-1',
  excluded: { incomplete: 0, non_completed: 1 },
  warnings: ['2 笔交易金额缺失，未计入价格区间'],
}

async function mock(page: Page): Promise<void> {
  await page.route('**/api/v1/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path.endsWith('/meta/bootstrap')) return route.fulfill({ json: meta })
    if (path === '/api/v1/transfers') return route.fulfill({ json: listResponse })
    if (path === '/api/v1/transfers/stats') return route.fulfill({ json: stats })
    if (path === '/api/v1/alerts') return route.fulfill({ json: { items: [], total: 0 } })
    if (path === '/api/v1/clubs') return route.fulfill({ json: { items: [], total: 0 } })
    if (path === '/api/v1/transfer-candidates') return route.fulfill({ json: { items: [], total: 0 } })
    return route.fulfill({ json: {} })
  })
}

async function open(page: Page): Promise<void> {
  await page.addInitScript(() => {
    window.localStorage.clear()
    window.localStorage.setItem('scoutmind.onboardingDismissed', '1')
  })
  await page.goto('/transfers')
}

test('第一屏：类型分布、待完成与数据限制口径', async ({ page }) => {
  await mock(page)
  await open(page)

  const types = page.locator('.transfer-types')
  await expect(types).toBeVisible()
  await expect(types).toContainText('当前页类型分布')
  await expect(types).toContainText('永久转会 · 2')
  await expect(types).toContainText('租借 · 1')
  await expect(types).toContainText('自由签约 · 1')
  await expect(types).toContainText('待完成 · 1')
  await expect(types).toContainText('附加条款不计入已支付金额')

  const insight = page.locator('.insight')
  await expect(insight).toContainText('数据限制')
  await expect(insight).toContainText('2 笔交易金额缺失')
})

test('成交明细：按已支付费用排序，未知金额沉底', async ({ page }) => {
  await mock(page)
  await open(page)

  const rows = page.locator('.sm-table__row:visible')
  await expect(rows.first()).toContainText('Marco Rossi')

  const sortButton = page.getByRole('button', { name: /已支付费用/ })
  await sortButton.click()
  await expect(rows.first()).toContainText('Ivan Petrov')

  await sortButton.click()
  await expect(rows.first()).toContainText('Marco Rossi')
})

test('未知金额显示 —，待完成不显示为已完成', async ({ page }) => {
  await mock(page)
  await open(page)

  const freeRow = page.locator('.sm-table__row:visible').filter({ hasText: 'Noah Grant' })
  await expect(freeRow).toContainText('—')
  await expect(freeRow).not.toContainText('€0')

  const pendingRow = page.locator('.sm-table__row:visible').filter({ hasText: 'Luis Moreno' })
  await expect(pendingRow).toContainText('待完成')
  await expect(pendingRow).not.toContainText('已完成')
})
