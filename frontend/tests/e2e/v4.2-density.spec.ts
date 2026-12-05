import { test, expect, type Page } from '@playwright/test'

/**
 * V4.2 P9 信息密度契约：去掉重复标题与重复状态信息，同样的内容只出现一次。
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
      transfer_count: 0,
      last_import_at: '2026-11-26T10:00:00Z',
    },
  ],
  data_sources: [],
  capabilities: { live_reader: true, save_parser: true, agent_llm: false, watchlist: true, transfer_intelligence: true },
  warnings: [],
}

const overview = {
  save: meta.saves[0],
  players: 60,
  snapshots: 120,
  transfers: 0,
  clubs: 12,
  completed_transfer_value: null,
  watchlist: 0,
  alerts: 0,
  coverage: {},
  last_import: null,
  trend: [],
}

async function mock(page: Page): Promise<void> {
  await page.route('**/api/v1/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path.endsWith('/meta/bootstrap')) return route.fulfill({ json: meta })
    if (path === '/api/v1/analytics/overview') return route.fulfill({ json: overview })
    if (path === '/api/v1/recruitment/search') {
      return route.fulfill({ json: { items: [], total: 0, grade_rules: '', criteria: {}, data_gaps: [], algorithm_version: 'test' } })
    }
    if (path === '/api/v1/recruitment/hidden-value') {
      return route.fulfill({ json: { items: [], total: 0, rules: { evaluated: [], unavailable: [] }, method: '', algorithm_version: 'test' } })
    }
    if (path === '/api/v1/recruitment/shortlists') return route.fulfill({ json: { items: [] } })
    if (path === '/api/v1/players') return route.fulfill({ json: { items: [], total: 0 } })
    if (path === '/api/v1/imports') return route.fulfill({ json: { items: [], total: 0 } })
    if (path === '/api/v1/transfers') return route.fulfill({ json: { items: [], total: 0, coverage: {} } })
    if (path === '/api/v1/transfers/stats') {
      return route.fulfill({
        json: {
          sample_size: 0,
          currency: 'EUR',
          median: null,
          p25: null,
          p75: null,
          mean: null,
          min: null,
          max: null,
          distribution: [],
          filters: {},
          coverage: {},
          algorithm_version: 'test',
          excluded: { incomplete: 0, non_completed: 0 },
          warnings: [],
        },
      })
    }
    return route.fulfill({ json: {} })
  })
  await page.addInitScript(() => {
    window.localStorage.clear()
    window.localStorage.setItem('scoutmind.onboardingDismissed', '1')
  })
}

test('引援机会：标题只出现一次，说明不再重复', async ({ page }) => {
  await mock(page)
  await page.goto('/recruitment')

  await expect(page.getByRole('heading', { name: '优先机会', level: 2 })).toHaveCount(1)
  await expect(page.locator('.opps__hint')).toHaveCount(1)
})

test('首页：存档只在页头出现，同步时间只在顶栏出现', async ({ page }) => {
  await mock(page)
  await page.goto('/')

  // 存档只在右侧存档卡出现一次，页头不再重复。
  await expect(page.locator('.season-card')).toHaveCount(1)
  await expect(page.locator('.season-card')).toContainText('当前存档')
  await expect(page.locator('.page-header')).not.toContainText('最近同步')
  // 同步状态由顶栏统一承担，避免页面内重复展示。
  await expect(page.locator('.topbar .sync-chip')).toContainText(/数据已同步|演示数据|尚未同步/)
})
