import { test, expect, type Page } from '@playwright/test'

/**
 * V4.2 P7 首页总监工作台契约：状态条 → 总监简报 → 指标 → 次级信息；
 * 简报先回答最大问题/机会/合同风险/关注球员/下一步，图表默认折叠。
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

const member = (id: number, name: string, position: string, age: number) => ({
  instance_id: id,
  name,
  position,
  slot: position,
  position_group: 'MF',
  age,
  ca: 140,
  pa: 150,
  market_value: 18_000_000,
  wage: 45_000,
  contract_end: '2029-06-30',
  minutes_played: 1800,
  appearances: 22,
  fit_score: 70,
  fit_role: null,
})

const overview = {
  save: meta.saves[0],
  players: 60,
  snapshots: 120,
  transfers: 4,
  clubs: 12,
  completed_transfer_value: 52_000_000,
  watchlist: 5,
  alerts: 2,
  coverage: { wage: 1, contract: 0.5 },
  last_import: {
    id: 7,
    source: 'save_file',
    status: 'succeeded',
    received_at: '2026-11-26T09:58:00Z',
    finished_at: '2026-11-26T10:00:00Z',
    players: 60,
    transfers: 4,
  },
  trend: [],
}

const squad = {
  save_id: 1,
  club: { id: 3, name: 'Northbridge United', league: 'Premier Division', nation: 'England' },
  squad_size: 24,
  score: 71.4,
  profile: { key: 'default', name: '均衡模板', weights: {} },
  components: [
    { key: 'coverage', label: '覆盖', value: 78, weight: 0.2, evidence: ['24 名'], missing: [], available: true },
    { key: 'wage', label: '工资', value: null, weight: 0.2, evidence: [], missing: ['缺少工资字段'], available: false },
  ],
  depth: [
    {
      slot: 'ST',
      slot_name: '中锋',
      count: 1,
      required: 2,
      importance: 3,
      coverage: 50,
      depth_quality: 42,
      status: 'thin',
      suggestion: '仅有 1 名可用中锋，建议补强。',
      players: [member(12, 'Mario Bianchi', 'ST', 27)],
    },
  ],
  age_structure: { average_age: 26.1, median_age: 25.5, buckets: [], missing: [] },
  wage_structure: { total: null, median: null, max: null, top3_share: null, earners: 0, top_earners: [], missing: ['缺少工资字段'] },
  contracts: {
    today: '2026-11-28',
    buckets: { '12m': [] },
    at_risk_count: 2,
    at_risk_names: ['Ethan Cole', 'Noah Grant'],
    missing: [],
  },
  weakness: [
    {
      slot: 'ST',
      slot_name: '中锋',
      severity: 2.4,
      count: 1,
      required: 2,
      status: 'thin',
      suggestion: '仅有 1 名可用中锋，建议补强。',
      evidence: ['位置人数 1 < 要求 2'],
    },
  ],
  succession: [
    {
      player: member(31, 'Ethan Cole', 'CM', 31),
      internal_options: [],
      ready_now: [],
      external_profile: { slot: 'CM', slot_name: '中前卫', age_max: 26, ca_floor: 130, pa_floor: 150, key_attributes: [], note: '寻找同位置接班人' },
      verdict: '队内暂无即战力接班人，建议外部引援。',
    },
  ],
  composition: { available: false, source: null, buckets: {}, counts: {}, missing: [] },
  algorithm_version: 'test',
  data_gaps: [],
}

const hiddenValue = {
  items: [
    {
      rule: 'contract_year',
      rule_label: '合同年低估',
      signal: 0.72,
      player: {
        instance_id: 55,
        name: 'Rafael Souza',
        age: 24,
        position: 'ST',
        slot: 'ST',
        slot_name: '中锋',
        position_group: 'FW',
        ca: 136,
        pa: 162,
        market_value: 9_000_000,
        wage: null,
        contract_end: '2027-06-30',
        club: 'Coastal FC',
      },
      evidence: ['合同剩余 7 个月', '身价低于同年龄同位置中位数'],
      cost_estimate: { market_value: 9_000_000, wage: null, contract_end: '2027-06-30', currency: 'EUR', basis: '身价字段' },
    },
  ],
  total: 1,
  rules: { evaluated: [{ key: 'contract_year', label: '合同年低估' }], unavailable: [] },
  method: '规则扫描',
  algorithm_version: 'test',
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
  coverage: {},
  algorithm_version: 'test',
  excluded: { incomplete: 0, non_completed: 0 },
  warnings: [],
}

const transfers = {
  items: [
    {
      id: 1,
      player_instance_id: 1,
      player_name: 'Marco Rossi',
      from_club: 'Rivals FC',
      to_club: 'Northbridge United',
      transfer_type: 'permanent',
      status: 'completed',
      transfer_date: '2026-07-01',
      base_fee: 50_000_000,
      fee_paid: 50_000_000,
      addons_potential: null,
      effective_fee: 50_000_000,
      currency: 'EUR',
      player_age_at_transfer: 24,
      player_ca_at_transfer: 140,
      player_pa_at_transfer: 150,
      contract_remaining_months: 24,
      season: '2025/26',
      source: 'save_parser',
      confidence: 0.9,
      fee_components: null,
    },
  ],
  total: 1,
  coverage: {},
}

const datahub = {
  game: { connected: true, build: '26620374', label: 'FM27' },
  save: { detected: true, name: '测试存档', path: null },
  records: { players: 60, snapshots: 120, transfers: 4, clubs: 12 },
  last_sync: { status: 'succeeded', source: 'save_file', received_at: '2026-11-26T09:58:00Z', finished_at: '2026-11-26T10:00:00Z', players: 60, transfers: 4 },
  health: { status: 'ok', issues: [] },
  needs_confirmation: { unresolved_players: 0, identity_conflicts: 0, quarantined_rows: 0, total: 0 },
  repairs: {},
}

async function mock(page: Page): Promise<void> {
  await page.route('**/api/v1/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path.endsWith('/meta/bootstrap')) return route.fulfill({ json: meta })
    if (path === '/api/v1/analytics/overview') return route.fulfill({ json: overview })
    if (path === '/api/v1/squad/overview') return route.fulfill({ json: squad })
    if (path === '/api/v1/recruitment/hidden-value') return route.fulfill({ json: hiddenValue })
    if (path === '/api/v1/transfers/stats') return route.fulfill({ json: stats })
    if (path === '/api/v1/transfers') return route.fulfill({ json: transfers })
    if (path === '/api/v1/players') {
      return route.fulfill({
        json: {
          items: [
            { ...member(2, 'Noah Grant', 'CM', 27), market_value: 22_000_000 },
            { ...member(3, 'Luca Ferri', 'CM', 23), market_value: 17_000_000 },
          ],
          total: 2,
        },
      })
    }
    if (path === '/api/v1/imports') return route.fulfill({ json: { items: [], total: 0 } })
    if (path === '/api/v1/data-hub/status') return route.fulfill({ json: datahub })
    if (path === '/api/v1/saves/1/user-club') {
      return route.fulfill({ json: { club: squad.club, source_label: '报文声明', confidence: 0.95, assignment_source: 'extracted' } })
    }
    return route.fulfill({ json: {} })
  })
}

async function open(page: Page): Promise<void> {
  await page.addInitScript(() => {
    window.localStorage.clear()
    window.localStorage.setItem('scoutmind.onboardingDismissed', '1')
  })
  await page.goto('/')
}

test('第一屏顺序：球队 Hero → KPI → 总监建议 → 阵容短板', async ({ page }) => {
  await mock(page)
  await open(page)

  const hero = page.locator('.page-header')
  await expect(hero).toBeVisible()
  await expect(hero).toContainText('Northbridge United')
  await expect(hero).toContainText('当前存档')

  const kpis = page.locator('.sm-grid--4')
  await expect(kpis).toBeVisible()
  await expect(kpis).toContainText('一线队人数')
  await expect(kpis).toContainText('平均年龄')
  await expect(kpis).toContainText('阵容评分')
  await expect(kpis).toContainText('球队身价')

  const brief = page.locator('.advice-list')
  await expect(brief).toBeVisible()

  const heroBox = await hero.boundingBox()
  const kpiBox = await kpis.boundingBox()
  const briefBox = await brief.boundingBox()
  expect(heroBox!.y).toBeLessThan(kpiBox!.y)
  expect(kpiBox!.y).toBeLessThan(briefBox!.y)
})

test('总监简报：五个问题都有可追溯结论与入口', async ({ page }) => {
  await mock(page)
  await open(page)

  const brief = page.locator('.advice-list')
  for (const label of ['最大问题', '引援机会', '合同风险', '值得关注球员', '下一步']) {
    await expect(brief).toContainText(label)
  }
  await expect(brief).toContainText('中锋 人手不足')
  await expect(brief).toContainText('Rafael Souza')
  await expect(brief).toContainText('2 名球员合同已到期或 6 个月内到期')
  await expect(brief.getByRole('button')).toHaveCount(5)
})

test('没有空壳模块：提醒、球员与折叠区都有真实内容或明确说明', async ({ page }) => {
  await mock(page)
  await open(page)

  await expect(page.getByText('阵容短板：中锋')).toBeVisible()
  await expect(page.getByText('2 名球员合同需要关注')).toBeVisible()
  await expect(page.getByText('Noah Grant').first()).toBeVisible()

  const details = page.locator('details.sm-details')
  await expect(details).toHaveCount(1)
  await expect(details).not.toHaveAttribute('open', '')
  await expect(details.locator('summary')).toContainText('更多数据洞察')
})
