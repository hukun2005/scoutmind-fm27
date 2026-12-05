import { test, expect, type Page } from '@playwright/test'

/**
 * UIUX 2.1 契约：首页球队身价/合同风险/真实资金流向、转会页右侧分析与交易明细抽屉、
 * AI 转会总监三段式决策工作台，以及数据可信度状态必须带文字。
 */

const meta = {
  product: 'ScoutMind',
  version: '4.3.2',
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

const contractEntry = (id: number, name: string, end: string, value: number | null) => ({
  instance_id: id,
  name,
  name_zh: null,
  contract_end: end,
  age: 29,
  ca: 140,
  pa: 150,
  wage: 45_000,
  market_value: value,
})

const squad = {
  save_id: 1,
  club: { id: 3, name: 'Northbridge United', league: 'Premier Division', nation: 'England' },
  squad_size: 24,
  score: 71.4,
  profile: { key: 'default', name: '均衡模板', weights: {} },
  components: [{ key: 'coverage', label: '覆盖', value: 78, weight: 0.2, evidence: [], missing: [], available: true }],
  depth: [],
  age_structure: { average_age: 26.1, median_age: 25.5, buckets: [], missing: [] },
  wage_structure: { total: null, median: null, max: null, top3_share: null, earners: 0, top_earners: [], missing: [] },
  contracts: {
    today: '2026-11-28',
    buckets: {
      expired: [],
      '6m': [contractEntry(41, 'Ethan Cole', '2027-04-30', 12_000_000)],
      '12m': [contractEntry(42, 'Noah Grant', '2027-10-31', null)],
      '24m': [],
      later: [],
      unknown: [],
    },
    at_risk_count: 2,
    at_risk_names: ['Ethan Cole', 'Noah Grant'],
    missing: [],
  },
  weakness: [],
  succession: [],
  composition: { available: false, source: null, buckets: {}, counts: {}, missing: [] },
  algorithm_version: 'test',
  data_gaps: [],
}

const transfer = (
  id: number,
  playerName: string,
  type: string,
  status: string,
  fee: number | null,
  paid: number | null,
  addons: number | null,
  components: unknown[] | null,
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
  fee_paid: paid,
  addons_potential: addons,
  effective_fee: fee,
  currency: 'EUR',
  player_age_at_transfer: 24,
  player_ca_at_transfer: 140,
  player_pa_at_transfer: 150,
  contract_remaining_months: 24,
  season: '2025/26',
  source: 'save_parser',
  confidence: 0.9,
  fee_components: components,
})

const transfers = {
  items: [
    transfer(1, 'Marco Rossi', 'permanent', 'completed', 50_000_000, 50_000_000, 1_000_000, [
      { type: 'installment', amount: 10_000_000, status: 'scheduled', due_date: '2027-01-01', condition: null },
      { type: 'addon', amount: 1_000_000, status: 'untriggered', due_date: null, condition: '出场 20 次' },
    ], '2026-07-01', 'Rivals FC', 'Northbridge United'),
    transfer(2, 'Noah Grant', 'free', 'completed', null, null, null, null, '2026-08-01', 'Free Agents', 'Northbridge United'),
    transfer(3, 'Luis Moreno', 'permanent', 'pending', 30_000_000, null, null, null, '2026-09-01', 'Northbridge United', 'Capital City'),
  ],
  total: 3,
  coverage: { fee: 0.67, contract: 1 },
}

const transferStats = {
  sample_size: 2,
  currency: 'EUR',
  median: 2_000_000,
  p25: 2_000_000,
  p75: 50_000_000,
  mean: 26_000_000,
  min: 2_000_000,
  max: 50_000_000,
  distribution: [],
  filters: {},
  coverage: { fee: 0.67 },
  algorithm_version: 'transfer-test-1',
  excluded: { incomplete: 0, non_completed: 1 },
  warnings: [],
}

const flow = {
  club: { id: 3, name: 'Northbridge United' },
  currencies: [
    {
      currency: 'EUR',
      buy_total: 50_000_000,
      sell_total: 12_000_000,
      loan_in_fee: 2_000_000,
      loan_out_fee: 0,
      net: 40_000_000,
      counts: { permanent_buy: 1, permanent_sell: 1, loan_in: 1, loan_out: 0, free: 1 },
      unknown_fee: 1,
    },
  ],
  excluded: { pending: 1 },
  note: '只统计 completed；租借费用单列',
}

const opportunity = {
  opportunity_id: 1,
  instance_id: 55,
  player_name: 'Rafael Souza',
  club_id: 9,
  club_name: 'Coastal FC',
  position: 'ST',
  age: 24,
  market_value: 9_000_000,
  wage: null,
  contract_end: '2027-06-30',
  contract_remaining_months: 7,
  contract_bucket: '6m',
  listed: false,
  loan_listed: false,
  set_for_release: false,
  opportunity_type: 'contract_expiring',
  verified_status: 'inferred',
  confidence: 0.6,
  source: 'rule_scan',
  is_primary: true,
  scores: { ability: 70, squad_fit: 80, opportunity: 75, financial: null, overall: 76, confidence: 0.6 },
  recommendation_group: 'attack',
  detail: {},
  types: ['contract_expiring'],
  first_seen_at: '2026-11-27T00:00:00Z',
  last_seen_at: '2026-11-28T00:00:00Z',
}

const overview = {
  save_id: 1,
  player_count: 60,
  players_with_contract: 55,
  transfer_count: 4,
  negotiations_total: 2,
  message: '报价由确定性引擎计算。',
  capabilities: { auto_transfer_history: false },
}

const learning = {
  save_id: 1,
  available: true,
  data_version: 'learning-1',
  totals: { cases: 12, completed_transfers: 9, negotiation_cases: 3, demo_cases: 0 },
  by_type: { permanent: 6 },
  confidence: 'medium',
  patterns: [],
  message: null,
}

const onlineLearning = {
  save_id: 1,
  status: 'active',
  status_label: '运行中',
  enabled: true,
  paused: false,
  save_name: '测试存档',
  last_monitor_at: '2026-11-28T10:00:00Z',
  last_event_at: '2026-11-28T09:00:00Z',
  last_learning_at: '2026-11-28T09:30:00Z',
  counts: { events_observed: 20, events_confirmed: 12, confirmed_transfers: 9, global_clubs: 5, focus_clubs: 3 },
  latest_error: null,
  coverage: { transfer_history_available: true, native_reader_transfers: false, offers_available: true, note: '需手动导入' },
  engine_version: 'online-1',
}

async function mockCommon(page: Page): Promise<void> {
  await page.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname
    if (path.endsWith('/meta/bootstrap')) return route.fulfill({ json: meta })
    if (path === '/api/v1/system/data-health') {
      return route.fulfill({
        json: {
          save: { id: 1, name: '测试存档', game_date: '2026-11-28', game_clock: {} },
          players: { count: 60, linked: 60, unlinked: 0, missing_source_field: 0 },
          clubs: { count: 12, linked_players: 60 },
          transfers: { count: 4, completed: 3, by_status: {}, read_status: 'SUPPORTED_EMPTY', read_counts: {} },
          opportunities: { active: 1, confirmed: 0, inferred: 1 },
          status: { level: 'ok', label: '正常', reasons: [] },
          last_updated_at: null,
          background: { active: 0, latest: null },
          can_repair: false,
          notes: [],
        },
      })
    }
    if (path === '/api/v1/squad/overview') return route.fulfill({ json: squad })
    if (path === '/api/v1/visualizations/transfer-flow') return route.fulfill({ json: flow })
    if (path === '/api/v1/transfers') return route.fulfill({ json: transfers })
    if (path === '/api/v1/transfers/stats') return route.fulfill({ json: transferStats })
    if (path === '/api/v1/clubs') return route.fulfill({ json: { items: [], total: 0 } })
    if (path === '/api/v1/transfer-candidates') return route.fulfill({ json: { items: [], total: 0 } })
    if (path === '/api/v1/alerts') return route.fulfill({ json: { items: [], total: 0 } })
    if (path === '/api/v1/analytics/overview') {
      return route.fulfill({
        json: {
          save: meta.saves[0],
          players: 60,
          snapshots: 120,
          transfers: 4,
          clubs: 12,
          completed_transfer_value: 52_000_000,
          watchlist: 0,
          alerts: 0,
          coverage: { wage: 1, contract: 1 },
          last_import: { id: 1, source: 'save_file', status: 'succeeded', received_at: '2026-11-26T10:00:00Z', finished_at: '2026-11-26T10:00:00Z', players: 60, transfers: 4 },
          trend: [],
        },
      })
    }
    if (path === '/api/v1/players') return route.fulfill({ json: { items: [], total: 0 } })
    if (path === '/api/v1/imports') return route.fulfill({ json: { items: [], total: 0 } })
    if (path === '/api/v1/data-hub/status') {
      return route.fulfill({
        json: {
          game: { connected: true, build: '26620374', label: 'FM27' },
          save: { detected: true, name: '测试存档', path: null },
          records: { players: 60, snapshots: 120, transfers: 4, clubs: 12 },
          last_sync: { status: 'succeeded', source: 'save_file', received_at: '2026-11-26T10:00:00Z', finished_at: '2026-11-26T10:00:00Z', players: 60, transfers: 4 },
          health: { status: 'ok', issues: [] },
          needs_confirmation: { unresolved_players: 0, identity_conflicts: 0, quarantined_rows: 0, total: 0 },
          repairs: {},
        },
      })
    }
    if (path === '/api/v1/recruitment/hidden-value') return route.fulfill({ json: { items: [], total: 0, rules: { evaluated: [], unavailable: [] }, method: '规则扫描', algorithm_version: 'test' } })
    return route.fulfill({ json: {} })
  })
}

async function open(page: Page, path: string): Promise<void> {
  await page.addInitScript(() => {
    window.localStorage.clear()
    window.localStorage.setItem('scoutmind.onboardingDismissed', '1')
  })
  await page.goto(path)
}

test('首页：四项关键指标、合同风险与真实转会资金流向', async ({ page }) => {
  await mockCommon(page)
  await open(page, '/')

  for (const label of ['一线队人数', '平均年龄', '阵容评分', '球队身价']) {
    await expect(page.getByText(label, { exact: true })).toBeVisible()
  }
  // 合同风险来自合同分桶，显示真实到期日与风险等级文字。
  await expect(page.getByText('合同风险提醒').first()).toBeVisible()
  const riskList = page.locator('.risk-table')
  await expect(riskList.getByText('Ethan Cole')).toBeVisible()
  await expect(riskList.getByText('6 个月内')).toBeVisible()
  await expect(page.getByText('合同日期来自游戏字段')).toBeVisible()

  // 资金流向只使用已完成交易，买入与卖出分开。
  await expect(page.getByText('转会资金流向')).toBeVisible()
  await expect(page.getByText(/买入 1 笔/)).toBeVisible()
})

test('转会页：四项关键指标、租借口径、右侧分析区与交易明细抽屉', async ({ page }) => {
  await mockCommon(page)
  await open(page, '/transfers')

  for (const label of ['已验证成交', '买入总额（EUR）', '卖出总额（EUR）', '附加条款']) {
    await expect(page.locator('.kpi').getByText(label, { exact: true })).toBeVisible()
  }
  await expect(page.getByText(/租借 1 笔/).first()).toBeVisible()

  const analysis = page.getByTestId('transfer-analysis')
  await expect(analysis).toBeVisible()
  await expect(analysis.getByText('当前页费用结构')).toBeVisible()
  await expect(analysis.getByText('附加条款上限', { exact: true })).toBeVisible()
  await expect(analysis.getByText('不计入已支付', { exact: true })).toBeVisible()

  // 点击未知金额的自由转会：抽屉必须显示 —，而不是 €0。
  const freeRow = page.locator('.sm-table__row:visible').filter({ hasText: 'Noah Grant' })
  await freeRow.click()
  const drawer = page.getByTestId('transfer-drawer')
  await expect(drawer).toBeVisible()
  await expect(drawer.getByText('金额口径')).toBeVisible()
  await expect(drawer.getByText('附加条款上限（未计入已支付）')).toBeVisible()
  await expect(drawer.getByText('实际已支付费用')).toBeVisible()
  await expect(drawer).toContainText('—')
  await expect(drawer).not.toContainText('€0')
  await expect(drawer.getByText('已验证').first()).toBeVisible()

  // 待完成交易不会显示为已完成。
  const pendingRow = page.locator('.sm-table__row:visible').filter({ hasText: 'Luis Moreno' })
  await expect(pendingRow).toContainText('待完成')
  await expect(pendingRow).not.toContainText('已完成')
})

test('AI 转会总监：三段式决策工作台与可信度标记', async ({ page }) => {
  await page.route('**/api/v1/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path.endsWith('/meta/bootstrap')) return route.fulfill({ json: meta })
    if (path.endsWith('/transfer-director/overview')) return route.fulfill({ json: overview })
    if (path.endsWith('/transfer-director/opportunities/summary')) {
      return route.fulfill({
        json: {
          save_id: 1,
          scan_version: '1',
          last_scan_at: '2026-11-28T09:00:00Z',
          counts: { listed: 2, loan_listed: 1, release_listed: 0, contract_expiring: 3, ai_inferred: 1, new_24h: 2 },
          groups: {},
          alerts_unread: 0,
        },
      })
    }
    if (path.endsWith('/transfer-director/opportunities')) return route.fulfill({ json: { items: [opportunity], total: 1 } })
    if (path.endsWith('/transfer-director/alerts')) return route.fulfill({ json: { items: [], unread: 0 } })
    if (path.endsWith('/transfer-director/club-links/health')) {
      return route.fulfill({ json: { linked: 60, total_players: 60, states: { MISSING_SOURCE_FIELD: 0 } } })
    }
    if (path.endsWith('/transfer-director/clubs')) return route.fulfill({ json: { items: [], total: 0 } })
    if (path.endsWith('/transfer-director/negotiations')) return route.fulfill({ json: { items: [], total: 0 } })
    if (path.endsWith('/transfer-director/strategy-cases')) return route.fulfill({ json: { items: [], total: 0, available: true, message: null } })
    if (path.endsWith('/transfer-director/strategy-insights')) return route.fulfill({ json: { available: true, patterns: [], totals: {}, message: null } })
    if (path.endsWith('/transfer-learning/status')) return route.fulfill({ json: onlineLearning })
    if (path.endsWith('/transfer-learning/focus-clubs')) return route.fulfill({ json: { items: [], total: 0 } })
    if (path.endsWith('/transfer-learning/activity')) return route.fulfill({ json: { items: [], total: 0 } })
    if (path.endsWith('/transfer-director/learning-status')) return route.fulfill({ json: learning })
    if (path.endsWith('/transfer-director/transfers')) return route.fulfill({ json: { items: [], total: 0, coverage: {} } })
    if (path === '/api/v1/transfers') return route.fulfill({ json: { items: [], total: 0, coverage: {} } })
    if (path.endsWith('/transfer-director/club-summary')) return route.fulfill({ json: { club_id: 3, club_name: 'Northbridge United' } })
    return route.fulfill({ json: {} })
  })
  await open(page, '/transfer-director')

  await expect(page.getByRole('heading', { name: '市场机会' })).toBeVisible()
  await expect(page.getByRole('heading', { name: '交易决策' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'AI 学习成果' })).toBeVisible()

  const command = page.getByRole('region', { name: '决策工作台' })
  await expect(command.getByText('Rafael Souza')).toBeVisible()
  await expect(command.getByText('AI 推测').first()).toBeVisible()
  await expect(command.getByText('合同即将到期')).toBeVisible()
  await expect(command.getByText('已学习成交')).toBeVisible()
})
