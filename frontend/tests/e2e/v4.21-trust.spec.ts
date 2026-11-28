import { test, expect, type Page, type Route } from '@playwright/test'

/**
 * V4.2.1 P3 数据可信度契约：七个状态、来源、覆盖率与缺失说明必须同时可见。
 */

const meta = {
  product: 'ScoutMind',
  version: '4.2.1',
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
      player_count: 100,
      snapshot_count: 100,
      transfer_count: 0,
      last_import_at: '2026-11-26T10:00:00Z',
    },
  ],
  data_sources: [{ source: 'fm27_live_reader', records: 100, last_seen_at: '2026-11-26T10:00:00Z' }],
  capabilities: {
    live_reader: true,
    save_parser: true,
    agent_llm: false,
    watchlist: true,
    transfer_intelligence: true,
  },
  warnings: [],
}

const trust = {
  save_id: 1,
  generated_at: '2026-11-29T00:00:00Z',
  is_demo: false,
  sources: [{ source: 'fm27_live_reader', records: 100 }],
  players: 100,
  thresholds: { verified_at: 0.9, missing_below: 0.5 },
  metrics: [
    {
      key: 'ca_pa',
      label: 'CA / PA（当前能力 / 潜力）',
      state: 'verified',
      available: 100,
      total: 100,
      coverage: 1,
      source: 'FM27 导出字段（只读）',
      detail: 'CA 100/100，PA 100/100；缺失保持 NULL。',
    },
    {
      key: 'club_link',
      label: '俱乐部归属',
      state: 'missing',
      available: 0,
      total: 100,
      coverage: 0,
      source: 'Reader 俱乐部解析 + 人工确认',
      detail: '已解析 0/100；未解析的球员不计入阵容深度。',
    },
    {
      key: 'growth',
      label: '成长结论（canonical 可用点 ≥ 2）',
      state: 'insufficient',
      available: 0,
      total: 100,
      coverage: 0,
      source: 'Canonical 治理 + 成长规则',
      detail: '只有至少两个观测点才生成成长排名。',
    },
  ],
  notes: ['所有球员都只有一个观测日期：不生成成长率与趋势排名。'],
}

const overview = {
  total_snapshots: 100,
  unique_game_dates: 1,
  canonical_groups: 100,
  resolved_auto: 0,
  resolved_manual: 0,
  needs_review: 100,
  excluded: 0,
  quality_anomalies: 0,
  conflict_types: [],
}

async function mock(page: Page, responders: Record<string, (route: Route) => Promise<void> | void>): Promise<void> {
  await page.route('**/api/v1/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path.endsWith('/meta/bootstrap')) {
      await route.fulfill({ json: meta })
      return
    }
    const responder = responders[path]
    if (responder) {
      await responder(route)
      return
    }
    await route.fulfill({ json: {} })
  })
}

async function open(page: Page, path: string): Promise<void> {
  await page.addInitScript(() => {
    window.localStorage.clear()
    window.localStorage.setItem('scoutmind.onboardingDismissed', '1')
  })
  await page.goto(path)
}

test('治理页展示可信度状态、覆盖率、来源与限制说明', async ({ page }) => {
  await mock(page, {
    '/api/v1/data-quality/governance/overview': (route) => route.fulfill({ json: overview }),
    '/api/v1/data-quality/canonical/review-queue': (route) => route.fulfill({ json: { items: [], total: 0 } }),
    '/api/v1/data-quality/trust': (route) => route.fulfill({ json: trust }),
  })

  await open(page, '/governance')
  const panel = page.getByTestId('trust-panel')
  await expect(panel.getByText('数据可信度（全局）')).toBeVisible()
  await expect(panel.getByText('真实数据')).toBeVisible()

  const rows = panel.getByTestId('trust-metric')
  await expect(rows).toHaveCount(3)
  await expect(rows.nth(0).getByText('已验证')).toBeVisible()
  await expect(rows.nth(0).getByText('100%（100 / 100）')).toBeVisible()
  await expect(rows.nth(1).getByText('数据缺失')).toBeVisible()
  await expect(rows.nth(2).getByText('数据不足')).toBeVisible()
  await expect(panel.getByText('所有球员都只有一个观测日期：不生成成长率与趋势排名。')).toBeVisible()
})

test('发展页明确说明成长结论覆盖不足，而不是显示虚假排名', async ({ page }) => {
  await mock(page, {
    '/api/v1/development/board': (route) =>
      route.fulfill({ json: { items: [], total: 0, min_age: 23, algorithm_version: 'development-1', note: '' } }),
    '/api/v1/data-quality/trust': (route) => route.fulfill({ json: trust }),
  })

  await open(page, '/development')
  const strip = page.getByTestId('development-trust')
  await expect(strip).toBeVisible()
  await expect(strip.getByText('数据不足')).toBeVisible()
  await expect(strip.getByText('成长结论覆盖 0 / 100 名球员（需至少 2 个观测日期）')).toBeVisible()
  await expect(strip.getByText('只有至少两个观测点才生成成长排名。')).toBeVisible()
  // 空态仍然说明样本要求，不渲染任何虚构球员行
  await expect(page.getByText('还没有可分析的成长样本')).toBeVisible()
})
