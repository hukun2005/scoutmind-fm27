import { test, expect, type Page } from '@playwright/test'

/**
 * V4.2 P8 AI 决策体验契约：报告结构、事实/推断/缺失标注、来源、
 * 会话内最近分析，以及写操作前的确认与取消。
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

const directorContext = {
  save: { id: 1, name: '测试存档' },
  club: { id: 3, name: 'Northbridge United', league: 'Premier Division', nation: 'England' },
  counts: { players: 60, snapshots: 120, transfers: 4, statistics: 0, watchlist: 5 },
  data_completeness: 0.72,
  data_updated_at: '2026-11-26T10:00:00Z',
  data_gaps: ['没有赛季统计，产出与主力地位无法判断'],
}

const directorAnswer = {
  intent_label: '引援计划',
  conclusion: 'Northbridge United 当前最需要补强 ST，建议优先查看 1 名可负担候选。',
  sections: [
    {
      key: 'facts',
      title: '数据事实',
      reliability: 'fact',
      bullets: ['一线队 24 人，中锋只有 1 人，模板要求 2 人'],
      table: { columns: ['位置', '现有', '需要'], rows: [['ST', '1', '2']] },
    },
    {
      key: 'plan',
      title: '引援顺序',
      reliability: 'computed',
      bullets: ['第一步：锁定 ST 候选；第二步：核对合同与工资；第三步：决定报价或租借'],
    },
    {
      key: 'guess',
      title: '适配推断',
      reliability: 'inference',
      bullets: ['若球队使用高位压迫，需要更高跑动强度的中锋'],
    },
  ],
  recommendations: [
    {
      instance_id: 12,
      name: 'Mario Bianchi',
      age: 24,
      position: 'ST',
      club: 'Kingsport City',
      ca: 152,
      pa: 168,
      market_value: 35_000_000,
      score: 81.2,
      reason: 'ST 缺口评分 78（1/2 人）：综合评分靠前',
      actions: [{ label: '查看球员', target: '/players/12' }],
    },
  ],
  player_cards: [
    {
      instance_id: 12,
      name: 'Mario Bianchi',
      age: 24,
      position: 'ST',
      club: 'Kingsport City',
      ca: 152,
      pa: 168,
      market_value: 35_000_000,
      source_tool: 'director',
    },
  ],
  data_gaps: ['缺少赛季统计，无法判断主力地位'],
  citations: [{ tool: 'squad_overview', summary: '24 人，ST 缺口 1 人' }],
  disclaimers: ['结论是本地数据分析，不包含游戏内未提供的训练与伤病。'],
  mode: 'deterministic-rules',
  director: true,
  generated_at: '2026-11-27T10:00:00',
}

async function mock(page: Page): Promise<{ posts: Array<{ path: string }> }> {
  const posts: Array<{ path: string }> = []
  await page.route('**/api/v1/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    const method = route.request().method()
    if (path.endsWith('/meta/bootstrap')) return route.fulfill({ json: meta })
    if (path.endsWith('/agent/director/context')) return route.fulfill({ json: directorContext })
    if (path.endsWith('/agent/director/ask') && method === 'POST') return route.fulfill({ json: directorAnswer })
    if (path.endsWith('/watchlist/items') && method === 'POST') {
      posts.push({ path })
      return route.fulfill({ json: { id: 11, instance_id: 12, list_id: 1, list_name: '默认关注', status: 'watching', tag: null, note: null } })
    }
    if (path.endsWith('/watchlist/lists')) return route.fulfill({ json: { items: [{ id: 1, name: '默认关注', count: 0, is_default: true }], total: 1 } })
    if (path.endsWith('/watchlist/alerts')) return route.fulfill({ json: { items: [], total: 0, unread: 0 } })
    if (path.endsWith('/watchlist')) return route.fulfill({ json: { items: [], total: 0, lists: [] } })
    return route.fulfill({ json: {} })
  })
  return { posts }
}

async function open(page: Page): Promise<void> {
  await page.addInitScript(() => {
    window.localStorage.clear()
    window.localStorage.setItem('scoutmind.onboardingDismissed', '1')
  })
  await page.goto('/director')
}

test('报告结构：结论 → 依据（事实/计算/推断）→ 缺口 → 下一步 → 来源', async ({ page }) => {
  await mock(page)
  await open(page)

  await page.getByRole('button', { name: '我的球队最需要补强什么位置？' }).click()
  await expect(page.getByText('Northbridge United 当前最需要补强 ST')).toBeVisible()

  await expect(page.getByText('数据事实').first()).toBeVisible()
  await expect(page.getByText('规则计算').first()).toBeVisible()
  await expect(page.getByText('推断').first()).toBeVisible()
  await expect(page.getByText('风险与数据缺口')).toBeVisible()
  await expect(page.getByText('缺少赛季统计，无法判断主力地位')).toBeVisible()
  await expect(page.getByRole('article').getByText('下一步')).toBeVisible()
  await expect(page.getByText(/来源与声明 · 数据来源：squad_overview/)).toBeVisible()
  await expect(page.getByText('Mario Bianchi').first()).toBeVisible()
})

test('最近分析：本次会话记录可回填问题', async ({ page }) => {
  await mock(page)
  await open(page)

  await page.getByRole('button', { name: '我的球队最需要补强什么位置？' }).click()
  await expect(page.getByText('最近分析（本次会话）')).toBeVisible()

  const history = page.getByTitle('点击填入问题，再确认是否重新分析')
  await expect(history.first()).toContainText('我的球队最需要补强什么位置？')

  await page.getByRole('textbox').fill('')
  await history.first().click()
  await expect(page.getByRole('textbox')).toHaveValue('我的球队最需要补强什么位置？')
})

test('写操作确认：取消不会写入关注名单', async ({ page }) => {
  const { posts } = await mock(page)
  await open(page)

  await page.getByRole('button', { name: '我的球队最需要补强什么位置？' }).click()
  await expect(page.getByText('Mario Bianchi').first()).toBeVisible()

  await page.getByRole('button', { name: '加入关注' }).first().click()
  const dialog = page.locator('.el-message-box')
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('不会修改 FM27 存档或球员状态')

  await dialog.getByRole('button', { name: '取消' }).click()
  await expect(dialog).toHaveCount(0)
  expect(posts.filter((post) => post.path.endsWith('/watchlist/items'))).toHaveLength(0)
})
