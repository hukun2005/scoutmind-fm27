import { test, expect, type Page, type Route } from '@playwright/test'

/**
 * V4.2 P4 表现分析契约：覆盖、各位置最佳、被误用、状态变化口径，
 * 以及「统计完整 / 样本不足 / 统计缺失」的区分。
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

const metric = (key: string, label: string, total: number | null, per90: number | null, percentile: number | null) => ({
  key,
  label,
  total,
  per90,
  percentile,
  peer_sample: percentile === null ? 3 : 12,
  higher_is_better: true,
  available: total !== null,
})

const boardRow = (
  id: number,
  name: string,
  position: string,
  output: number | null,
  ability: number | null,
  verdict: string,
) => ({
  instance_id: id,
  name,
  age: 24,
  position,
  slot: position,
  slot_name: position,
  position_group: 'FW',
  club: 'Northbridge United',
  ca: 140,
  minutes_played: 1800,
  period: '2025/26',
  metrics: [],
  output_percentile: output,
  ability_percentile: ability,
  verdict,
})

const board = {
  items: [
    boardRow(1, 'Marco Rossi', 'ST', 0.88, 0.72, '表现超出能力'),
    boardRow(2, 'Ivan Petrov', 'ST', 0.42, 0.86, '表现低于能力'),
    boardRow(3, 'Daan de Vries', 'CB', 0.66, 0.64, '表现与能力相符'),
    boardRow(4, 'Kai Fischer', 'GK', null, null, '数据不足'),
    boardRow(5, 'Luis Moreno', 'CB', 0.51, 0.55, '表现与能力相符'),
  ],
  total: 5,
  excluded_below_minutes: 7,
  min_minutes: 300,
  slot: null,
  algorithm_version: 'perf-test-1',
  note: '只使用 statistics 赛季块',
}

const profile = {
  player: {
    instance_id: 1,
    name: 'Marco Rossi',
    position: 'ST',
    slot: 'ST',
    slot_name: '中锋',
    position_group: 'FW',
    club_id: 3,
    club: 'Northbridge United',
  },
  periods: [{ period: '2025/26', competition: 'Premier Division', appearances: 22, minutes_played: 1800, source: 'statistics' }],
  season: {
    period: '2025/26',
    competition: 'Premier Division',
    appearances: 22,
    minutes_played: 1800,
    goals: 14,
    assists: 6,
    xg: 11.2,
    source: 'statistics',
  },
  trend: {
    available: false,
    windows: ['season'],
    unavailable_windows: { match: '需要逐场统计' },
    season_over_season: null,
    reason: '存档只有单个赛季统计块，无法比较赛季间变化',
  },
  ability_vs_output: {
    available: true,
    ability_percentile: 0.72,
    output_percentile: 0.88,
    gap: 0.16,
    verdict: '表现优于属性预期',
    evidence: ['产出百分位 88% 高于能力百分位 72%'],
  },
  metrics: [
    metric('goals', '进球', 14, 0.7, 0.9),
    metric('assists', '助攻', 6, 0.3, null),
    metric('shots', '射门', 48, 2.4, 0.84),
  ],
  data_gaps: ['xG 部分场次缺失'],
  algorithm_version: 'perf-test-1',
}

async function mock(page: Page, overrides: Record<string, (route: Route) => Promise<void> | void> = {}): Promise<void> {
  await page.route('**/api/v1/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path.endsWith('/meta/bootstrap')) return route.fulfill({ json: meta })
    const override = overrides[path]
    if (override) return override(route)
    if (path === '/api/v1/performance/board') return route.fulfill({ json: board })
    if (path === '/api/v1/performance/metrics') {
      return route.fulfill({
        json: {
          position_metrics: { 前锋: [{ key: 'goals', label: '进球', per90: true, higher_is_better: true }] },
          note: '按位置使用不同指标',
        },
      })
    }
    if (path.startsWith('/api/v1/performance/player/')) return route.fulfill({ json: profile })
    return route.fulfill({ json: {} })
  })
}

async function open(page: Page): Promise<void> {
  await page.addInitScript(() => {
    window.localStorage.clear()
    window.localStorage.setItem('scoutmind.onboardingDismissed', '1')
  })
  await page.goto('/performance')
}

test('第一屏：覆盖、各位置最佳、被误用与状态变化口径', async ({ page }) => {
  await mock(page)
  await open(page)

  const insight = page.locator('.insight')
  await expect(insight).toBeVisible()
  await expect(insight).toContainText('表现结论')
  await expect(insight).toContainText('数据覆盖')
  await expect(insight).toContainText('5 名球员达到 300 分钟门槛')
  await expect(insight).toContainText('7 人因出场不足未参与排名')
  await expect(insight).toContainText('各位置最佳')
  await expect(insight).toContainText('Marco Rossi')
  await expect(insight).toContainText('可能被误用')
  await expect(insight).toContainText('Ivan Petrov')
  await expect(insight).toContainText('状态变化')
  await expect(insight).toContainText('逐场统计')
})

test('指标条：区分有百分位、低于能力与超出能力的人数', async ({ page }) => {
  await mock(page)
  await open(page)

  const strip = page.locator('.stat-strip')
  await expect(strip).toContainText('达到门槛')
  await expect(strip).toContainText('5 名')
  await expect(strip).toContainText('有同位置百分位')
  await expect(strip).toContainText('4 名')
  await expect(strip).toContainText('表现低于能力')
  await expect(strip).toContainText('1 名')
  await expect(strip).toContainText('表现超出能力')
})

test('单人明细：标注部分指标样本不足，并展示每 90 分钟与样本量', async ({ page }) => {
  await mock(page)
  await open(page)

  await expect(page.getByText('部分指标样本不足')).toBeVisible()
  const table = page.locator('.sm-table--dense')
  await expect(table).toContainText('每 90 分钟')
  await expect(table).toContainText('同位置百分位')
  await expect(table).toContainText('样本')
  await expect(page.getByText('趋势不可用')).toBeVisible()
  await expect(page.locator('.perf__gaps li').first()).toContainText('需要逐场统计')
})
