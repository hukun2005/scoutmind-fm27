import { test, expect, type Page, type Route } from '@playwright/test'

/**
 * V4.2 P5 引援机会契约：阵容缺口来源、优先机会的理由/风险/成本、
 * 推荐等级分组与数据覆盖（覆盖率低于 60% 记为数据不足）。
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

const player = (id: number, name: string, position: string) => ({
  instance_id: id,
  name,
  age: 23,
  position,
  slot: position,
  slot_name: position,
  position_group: 'MF',
  ca: 138,
  pa: 158,
  market_value: 18_000_000,
  wage: 45_000,
  contract_end: '2028-06-30',
  club: 'Rivals FC',
})

const dimensions = [
  { key: 'ability', label: '能力', value: 74, weight: 0.2, source: 'attributes', evidence: 'CA 138', missing: [] },
  { key: 'potential', label: '潜力', value: 82, weight: 0.2, source: 'attributes', evidence: 'PA 158', missing: [] },
  { key: 'fit', label: '适配', value: 70, weight: 0.2, source: 'template', evidence: '中前卫模板', missing: [] },
  { key: 'form', label: '表现', value: 68, weight: 0.15, source: 'statistics', evidence: '每 90 分钟', missing: [] },
  { key: 'value', label: '价值', value: 61, weight: 0.15, source: 'value', evidence: '身价', missing: [] },
  { key: 'room', label: '空间', value: 55, weight: 0.1, source: 'attributes', evidence: 'PA - CA', missing: [] },
]

const candidate = (
  id: number,
  name: string,
  score: number,
  grade: string,
  gradeLabel: string,
  coverage: number,
  risk: string,
) => ({
  player: player(id, name, 'CM'),
  score,
  grade,
  grade_label: gradeLabel,
  score_coverage: coverage,
  dimensions,
  position_template: { position: 'CM', weights: {}, attribute_score: 72, coverage },
  strengths: ['传球视野好', '中场拦截稳定'],
  risks: [risk],
  cost_estimate: { market_value: 18_000_000, wage: 45_000, contract_end: '2028-06-30', currency: 'EUR', basis: '身价字段' },
  algorithm_version: 'recruit-test-1',
  weights: {},
})

const searchResponse = {
  items: [
    candidate(1, 'Marco Rossi', 86.4, 'S', 'S · 强烈推荐', 0.92, '防守站位偶有失误'),
    candidate(2, 'Ivan Petrov', 78.1, 'A', 'A · 推荐', 0.8, '合同只剩一年'),
    candidate(3, 'Daan de Vries', 70.2, 'insufficient', '数据不足', 0.45, '缺少比赛统计'),
  ],
  total: 3,
  grade_rules: '覆盖率低于 60% 记为数据不足',
  criteria: {},
  data_gaps: ['缺少部分属性字段'],
  algorithm_version: 'recruit-test-1',
}

async function mock(page: Page, overrides: Record<string, (route: Route) => Promise<void> | void> = {}): Promise<void> {
  await page.route('**/api/v1/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path.endsWith('/meta/bootstrap')) return route.fulfill({ json: meta })
    const override = overrides[path]
    if (override) return override(route)
    if (path === '/api/v1/recruitment/search') return route.fulfill({ json: searchResponse })
    if (path === '/api/v1/recruitment/hidden-value') {
      return route.fulfill({
        json: {
          items: [],
          total: 0,
          rules: { evaluated: [{ key: 'release_clause', label: '解约金' }], unavailable: [{ key: 'wage', label: '工资' }] },
          method: '规则扫描',
          algorithm_version: 'recruit-test-1',
        },
      })
    }
    if (path === '/api/v1/recruitment/shortlists') return route.fulfill({ json: { items: [] } })
    return route.fulfill({ json: {} })
  })
}

async function open(page: Page, path = '/recruitment'): Promise<void> {
  await page.addInitScript(() => {
    window.localStorage.clear()
    window.localStorage.setItem('scoutmind.onboardingDismissed', '1')
  })
  await page.goto(path)
}

test('第一屏：阵容缺口来源、数据覆盖与不确定性', async ({ page }) => {
  await mock(page)
  await open(page, '/recruitment?slot=CB')

  const insight = page.locator('.insight')
  await expect(insight).toBeVisible()
  await expect(insight).toContainText('引援结论')
  await expect(insight).toContainText('阵容缺口')
  await expect(insight).toContainText('来自阵容分析的缺口：中后卫')
  await expect(insight).toContainText('数据覆盖')
  await expect(insight).toContainText('1 名评分覆盖率低于 60%')
  await expect(insight).toContainText('1 条隐藏价值规则因缺字段无法评估')
})

test('优先机会卡：理由、风险、成本与覆盖率同时可见', async ({ page }) => {
  await mock(page)
  await open(page)

  const card = page.locator('.opp-card').first()
  await expect(card).toContainText('Marco Rossi')
  await expect(card).toContainText('传球视野好')
  await expect(card).toContainText('防守站位偶有失误')
  await expect(card).toContainText('身价')
  await expect(card).toContainText('评分覆盖率 92%')
})

test('推荐等级分布：按优先级分组且不伪造缺失等级', async ({ page }) => {
  await mock(page)
  await open(page)

  const grades = page.locator('.recruit__grades')
  await expect(grades).toBeVisible()
  await expect(grades).toContainText('推荐等级分布')
  await expect(grades).toContainText('S · 强烈推荐 · 1')
  await expect(grades).toContainText('A · 推荐 · 1')
  await expect(grades).toContainText('数据不足 · 1')
  await expect(grades).not.toContainText('B ·')
})
