import { test, expect, type Page, type Route } from '@playwright/test'

/**
 * V4.2 P3 球员发展契约：规模、成长最快、停滞/下滑、重点关注、覆盖率与更新时间（样本窗口）。
 * 接口全部本地 mock；总人数使用 board.total，不把展示行数当成全库人数。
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

const player = (id: number, name: string, age: number) => ({
  instance_id: id,
  name,
  position: 'ST',
  slot: 'ST',
  slot_name: '中锋',
  position_group: 'FW',
  age,
  ca: 120,
  pa: 150,
  market_value: 10_000_000,
})

const row = (
  instanceId: number,
  name: string,
  age: number,
  classification: string,
  overall: number,
  band: string,
  bandLabel: string,
  caDelta: number,
) => ({
  player: player(instanceId, name, age),
  overall_per_month: overall,
  recent_per_month: overall,
  classification,
  ca_delta: caDelta,
  outlook: {
    band,
    label: bandLabel,
    probability: band === 'on_track' ? 0.9 : null,
    projected_low: 140,
    projected_high: 150,
    rationale: '基于近两次快照的区间估算',
    missing: [],
  },
  advice_top: { action: '保持一线队出场', reason: '成长稳定', confidence: 'medium', evidence: ['CA +12'] },
})

const board = {
  items: [
    row(1, 'Marco Rossi', 19, 'fast', 1.4, 'on_track', '大概率达到潜力区间', 14),
    row(2, 'Ivan Petrov', 24, 'flat', 0.0, 'gap', '与潜力区间有差距', 0),
    row(3, 'Daan de Vries', 22, 'steady', 0.5, 'close', '可能接近潜力区间', 8),
  ],
  total: 57,
  min_age: 23,
  algorithm_version: 'dev-test-1',
  note: '只统计至少有两个快照的球员；没有速率就没有成长结论',
}

const profile = {
  player: player(1, 'Marco Rossi', 19),
  points: [
    {
      snapshot_id: 101,
      date: '2025-01-01',
      observed_at: '2025-01-01T00:00:00Z',
      age: 18,
      ca: 108,
      pa: 150,
      market_value: 4_000_000,
      wage: null,
      minutes_played: 900,
      appearances: 12,
      goal_contributions: 4,
      ca_delta: null,
      value_delta: null,
      minutes_delta: null,
      change_label: '初始记录',
    },
    {
      snapshot_id: 102,
      date: '2026-09-01',
      observed_at: '2026-09-01T00:00:00Z',
      age: 19,
      ca: 122,
      pa: 150,
      market_value: 10_000_000,
      wage: null,
      minutes_played: 1800,
      appearances: 25,
      goal_contributions: 9,
      ca_delta: 14,
      value_delta: 6_000_000,
      minutes_delta: 900,
      change_label: 'CA +14，身价上涨',
    },
  ],
  rates: {
    intervals: [{ from: '2025-01-01', to: '2026-09-01', months: 20, ca_delta: 14, per_month: 0.7 }],
    overall_per_month: 0.7,
    recent_per_month: 0.7,
    classification: 'fast',
    formula: 'CA 变化 / 月数',
    sample_size: 1,
  },
  advice: [{ action: '保持一线队出场', reason: '成长稳定', confidence: 'medium', evidence: ['CA +14'] }],
  outlook: {
    band: 'on_track',
    label: '大概率达到潜力区间',
    probability: 0.9,
    projected_low: 140,
    projected_high: 150,
    rationale: '基于近两次快照的区间估算',
    missing: [],
  },
  data_gaps: [],
  algorithm_version: 'dev-test-1',
}

async function mock(page: Page, overrides: Record<string, (route: Route) => Promise<void> | void> = {}): Promise<void> {
  await page.route('**/api/v1/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path.endsWith('/meta/bootstrap')) return route.fulfill({ json: meta })
    const override = overrides[path]
    if (override) return override(route)
    if (path === '/api/v1/development/board') return route.fulfill({ json: board })
    if (path.startsWith('/api/v1/development/player/')) return route.fulfill({ json: profile })
    return route.fulfill({ json: {} })
  })
}

async function open(page: Page): Promise<void> {
  await page.addInitScript(() => {
    window.localStorage.clear()
    window.localStorage.setItem('scoutmind.onboardingDismissed', '1')
  })
  await page.goto('/development')
}

test('第一屏：规模、最快、停滞、重点关注与样本时间窗', async ({ page }) => {
  await mock(page)
  await open(page)

  const insight = page.locator('.insight')
  await expect(insight).toBeVisible()
  await expect(insight).toContainText('成长结论')
  await expect(insight).toContainText('覆盖与规模')
  await expect(insight).toContainText('共 57 名球员在两个以上游戏日期有观测')
  await expect(insight).toContainText('2025-01-01 → 2026-09-01')
  await expect(insight).toContainText('成长最快')
  await expect(insight).toContainText('Marco Rossi')
  await expect(insight).toContainText('停滞或下滑')
  await expect(insight).toContainText('Ivan Petrov')
  await expect(insight).toContainText('重点关注')
})

test('指标条：总人数来自 total，派生的成长/停滞计数标注为当前展示行', async ({ page }) => {
  await mock(page)
  await open(page)

  const strip = page.locator('.stat-strip')
  await expect(strip).toContainText('可分析球员')
  await expect(strip).toContainText('57 名')
  await expect(strip).toContainText('成长中')
  await expect(strip).toContainText('2 名')
  await expect(strip).toContainText('停滞 / 下滑')
  await expect(strip).toContainText('1 名')
  await expect(strip).toContainText('21 岁以下重点')
})

test('列表：展示成长分类，且副标题区分总数与当前展示行数', async ({ page }) => {
  await mock(page)
  await open(page)

  await expect(page.getByText('共 57 名可分析球员，当前展示前 3 名')).toBeVisible()
  const table = page.locator('.sm-table--clickable')
  await expect(table).toContainText('快速成长')
  await expect(table).toContainText('停滞')
  await expect(table).toContainText('稳定成长')
  await expect(table).toContainText('Marco Rossi')
})
