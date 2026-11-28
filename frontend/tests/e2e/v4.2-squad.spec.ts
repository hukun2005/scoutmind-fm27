import { test, expect, type Page, type Route } from '@playwright/test'

/**
 * V4.2 P2 阵容分析契约：结论优先、问题优先、补强入口、深度短板高亮。
 * 全部接口本地 mock，只验证信息架构与真实字段映射。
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
  capabilities: {
    live_reader: true,
    save_parser: true,
    agent_llm: false,
    watchlist: true,
    transfer_intelligence: true,
  },
  warnings: [],
}

const member = (id: number, name: string, position: string, ca: number | null) => ({
  instance_id: id,
  name,
  position,
  slot: position,
  position_group: 'MF',
  age: 25,
  ca,
  pa: ca === null ? null : ca + 8,
  market_value: 12_000_000,
  wage: 40_000,
  contract_end: '2029-06-30',
  minutes_played: 1800,
  appearances: 22,
  fit_score: 72,
  fit_role: null,
})

const overview = {
  save_id: 1,
  club: { id: 3, name: 'Northbridge United', league: 'Premier Division', nation: 'England' },
  squad_size: 24,
  score: 71.4,
  profile: { key: 'default', name: '均衡模板', weights: { coverage: 0.2, depth: 0.2, age: 0.15, fit: 0.15, wage: 0.15, potential: 0.15 } },
  components: [
    { key: 'coverage', label: '覆盖', value: 78, weight: 0.2, evidence: ['24 名一线队球员'], missing: [], available: true },
    { key: 'depth', label: '深度', value: 61, weight: 0.2, evidence: ['2 个位置低于最低人数'], missing: [], available: true },
    { key: 'age', label: '年龄', value: 66, weight: 0.15, evidence: ['平均 26.1 岁'], missing: [], available: true },
    { key: 'fit', label: '适配', value: 70, weight: 0.15, evidence: ['角色评分中位 70'], missing: [], available: true },
    { key: 'wage', label: '工资', value: null, weight: 0.15, evidence: [], missing: ['缺少工资字段'], available: false },
    { key: 'potential', label: '潜力', value: 74, weight: 0.15, evidence: ['3 名高潜力球员'], missing: [], available: true },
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
      players: [member(12, 'Mario Bianchi', 'ST', 152)],
    },
    {
      slot: 'CM',
      slot_name: '中前卫',
      count: 3,
      required: 2,
      importance: 2,
      coverage: 100,
      depth_quality: 78,
      status: 'ok',
      suggestion: '人数达标。',
      players: [member(21, 'Luca Ferri', 'CM', 140), member(22, 'Noah Grant', 'CM', 131)],
    },
  ],
  age_structure: { average_age: 26.1, median_age: 25.5, buckets: [], missing: [] },
  wage_structure: { total: null, median: null, max: null, top3_share: null, earners: 0, top_earners: [], missing: ['缺少工资字段'] },
  contracts: {
    today: '2026-11-28',
    buckets: { '12m': [{ instance_id: 31, name: 'Ethan Cole', contract_end: '2027-06-30', age: 29, ca: 138, pa: 140, wage: null, market_value: 8_000_000 }] },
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
      evidence: ['位置人数 1 < 要求 2', '替补质量 42%'],
    },
  ],
  succession: [],
  composition: { available: false, source: null, buckets: {}, counts: {}, missing: ['未导入阵容名单'] },
  algorithm_version: 'test',
  data_gaps: [],
}

async function mockSquad(page: Page, handlers: Record<string, (route: Route) => Promise<void> | void>): Promise<void> {
  await page.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname
    if (path.endsWith('/meta/bootstrap')) return route.fulfill({ json: meta })
    const handler = handlers[path]
    if (handler) return handler(route)
    if (path === '/api/v1/squad/overview') return route.fulfill({ json: overview })
    if (path === '/api/v1/squad/depth') {
      return route.fulfill({ json: { items: overview.depth, total: 2, squad_size: 24, missing_position: 1 } })
    }
    if (path === '/api/v1/squad/profiles') {
      return route.fulfill({ json: { items: [{ key: 'default', name: '均衡模板', is_default: true, weights: overview.profile.weights }], total: 1, default_weights: overview.profile.weights } })
    }
    if (path === '/api/v1/saves/1/user-club') {
      return route.fulfill({ json: { club: { id: 3, name: 'Northbridge United', league: 'Premier Division', nation: 'England' }, source_label: '报文声明', confidence: 0.95, assignment_source: 'extracted' } })
    }
    if (path === '/api/v1/clubs/search') return route.fulfill({ json: { items: [], total: 0 } })
    return route.fulfill({ json: {} })
  })
}

test('第一屏：阵容结论面板与问题优先的诊断顺序', async ({ page }) => {
  await page.addInitScript(() => {
    window.localStorage.clear()
    window.localStorage.setItem('scoutmind.onboardingDismissed', '1')
  })
  await mockSquad(page, {})
  await page.goto('/squad')

  const insight = page.locator('.insight')
  await expect(insight).toBeVisible()
  await expect(insight).toContainText('阵容结论')
  await expect(insight).toContainText('整体')
  await expect(insight).toContainText('最需要处理')
  await expect(insight).toContainText('最优先补强')
  await expect(insight).toContainText('下一步')
  await expect(insight).toContainText('中锋')
  await expect(page.getByRole('heading', { name: '阵容分析', level: 1 })).toBeVisible()

  // 诊断顺序：薄弱位置 → 替补深度 → 年龄 → 合同风险 → 潜力 → 优势 → 下一步。
  const labels = await page.locator('.diagnosis__label').allTextContents()
  expect(labels.slice(0, 4)).toEqual(['最明显薄弱位置', '替补深度', '主力年龄结构', '合同风险'])
  await expect(page.getByText('2 名球员合同已到期或即将到期').first()).toBeVisible()
})

test('深度表：人手不足的位置行被高亮，补强入口可跳转', async ({ page }) => {
  await page.addInitScript(() => {
    window.localStorage.clear()
    window.localStorage.setItem('scoutmind.onboardingDismissed', '1')
  })
  await mockSquad(page, {})
  await page.goto('/squad')

  await expect(page.locator('.priority__text')).toContainText('仅有 1 名可用中锋，建议补强。')
  await expect(page.locator('tr.depth-row--thin')).toHaveCount(1)
  await expect(page.getByRole('button', { name: '去引援' }).first()).toBeVisible()
})

test('评分失败时保留错误上下文与重试，不显示为空阵容', async ({ page }) => {
  await page.addInitScript(() => {
    window.localStorage.clear()
    window.localStorage.setItem('scoutmind.onboardingDismissed', '1')
  })
  await mockSquad(page, {
    '/api/v1/squad/overview': (route) =>
      route.fulfill({ status: 500, json: { error: { code: 'internal_error', message: '阵容计算失败' } } }),
  })
  await page.goto('/squad')

  await expect(page.getByText('阵容数据加载失败')).toBeVisible()
  await expect(page.getByText('阵容计算失败')).toBeVisible()
  await expect(page.getByText('还没有阵容数据')).toHaveCount(0)
})
