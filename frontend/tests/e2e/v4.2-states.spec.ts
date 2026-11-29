import { test, expect, type Page, type Route } from '@playwright/test'

/**
 * V4.2 P1 数据状态契约：Loading / No Data / Insufficient / Filtered Empty / Error。
 *
 * 全部接口使用本地 mock，只验证状态语义与交互入口；真实数据验收见 docs/v4.2。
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

type Responder = (route: Route, url: URL) => Promise<void> | void

/** Route `/api/v1/**` by exact pathname; unhandled paths return an empty object. */
async function mockApi(page: Page, responders: Record<string, Responder>): Promise<void> {
  await page.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname
    if (path.endsWith('/meta/bootstrap')) {
      await route.fulfill({ json: meta })
      return
    }
    const responder = responders[path]
    if (responder) {
      await responder(route, url)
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

test('状态 A · Loading：球员发展先给出当前任务，再接数据不足说明', async ({ page }) => {
  await mockApi(page, {
    '/api/v1/development/board': async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 700))
      await route.fulfill({
        json: { items: [], total: 0, min_age: 23, algorithm_version: 'test', note: '' },
      })
    },
  })

  await open(page, '/development')
  await expect(page.getByText('正在计算成长速率…')).toBeVisible()
  await expect(page.getByText('还没有可分析的成长样本')).toBeVisible({ timeout: 5000 })
})

test('状态 C · Insufficient：发展页说明快照要求、样本数与下一步', async ({ page }) => {
  await mockApi(page, {
    '/api/v1/development/board': (route) =>
      route.fulfill({
        json: {
          items: [],
          total: 0,
          min_age: 23,
          algorithm_version: 'test',
          note: '',
          empty_reason: { code: 'single_game_date', message: '全部快照都落在同一个游戏日期（2026-07-14）。' },
        },
      }),
  })

  await open(page, '/development')
  const state = page.locator('.empty-state')
  await expect(state).toContainText('还没有可分析的成长样本')
  await expect(state).toContainText('快照要求')
  await expect(state).toContainText('同一球员至少 2 个游戏日期')
  // 后端给出的真实原因必须显示，而不是通用文案。
  await expect(state).toContainText('全部快照都落在同一个游戏日期')
  await expect(state).toContainText('下一步')
  await expect(page.getByRole('link', { name: '同步游戏数据' })).toBeVisible()
})

test('状态 E · Error：发展页错误保留上下文并提供重试', async ({ page }) => {
  await mockApi(page, {
    '/api/v1/development/board': (route) =>
      route.fulfill({
        status: 500,
        json: { error: { code: 'internal_error', message: '测试用加载失败' } },
      }),
  })

  await open(page, '/development')
  await expect(page.getByText('成长数据加载失败')).toBeVisible()
  await expect(page.getByText('测试用加载失败')).toBeVisible()
  await expect(page.getByRole('button', { name: '重试' })).toBeVisible()
})

test('状态 C · Insufficient：表现分析说明 statistics 依赖与出场门槛', async ({ page }) => {
  await mockApi(page, {
    '/api/v1/performance/metrics': (route) =>
      route.fulfill({
        json: {
          position_metrics: {
            前锋: [{ key: 'goals', label: '进球', per90: true, higher_is_better: true }],
          },
          note: '按位置使用不同指标',
        },
      }),
    '/api/v1/performance/board': (route) =>
      route.fulfill({
        json: {
          items: [],
          total: 0,
          excluded_below_minutes: 12,
          min_minutes: 300,
          slot: null,
          algorithm_version: 'test',
          note: '',
        },
      }),
  })

  await open(page, '/performance')
  const state = page.locator('.empty-state')
  await expect(state).toContainText('还没有可分析的比赛统计')
  await expect(state).toContainText('statistics')
  await expect(state.locator('.empty-state__facts')).toContainText('低于门槛')
  await expect(state.locator('.empty-state__facts')).toContainText('12 人')
})

test('状态 D · Filtered Empty：关注名单区分筛选无结果与名单为空', async ({ page }) => {
  await mockApi(page, {
    '/api/v1/watchlist': (route) =>
      route.fulfill({
        json: {
          items: [],
          lists: [{ id: 5, name: 'U21 观察', created_at: '2026-01-01T00:00:00Z' }],
          total: 0,
        },
      }),
    '/api/v1/alerts': (route) => route.fulfill({ json: { items: [], total: 0 } }),
  })

  await open(page, '/watchlist')
  await expect(page.getByText('关注名单为空')).toBeVisible()

  await page.getByPlaceholder('搜索关注球员姓名').fill('zzz')
  await expect(page.getByText('没有符合当前筛选的关注球员')).toBeVisible({ timeout: 5000 })
  await expect(page.getByRole('button', { name: '清空筛选条件' })).toBeVisible()

  await page.getByRole('button', { name: '清空筛选条件' }).click()
  await expect(page.getByText('关注名单为空')).toBeVisible()
})

test('状态 B · No Data：球员对比给出结构预览但不渲染虚构数据', async ({ page }) => {
  await mockApi(page, {})
  await open(page, '/compare')

  await expect(page.getByText('至少选择 2 名球员')).toBeVisible()
  await expect(page.locator('.compare-preview')).toBeVisible()
  await expect(page.locator('.compare-preview')).toContainText('资料')
  await expect(page.locator('.compare-preview')).toContainText('能力')
  await expect(page.locator('.compare-preview')).toContainText('结论')
  await expect(page.getByText('最少要求')).toBeVisible()
})

test('状态 E · Error：阵容分析加载失败给出重试与错误码', async ({ page }) => {
  await mockApi(page, {
    '/api/v1/squad/overview': (route) =>
      route.fulfill({
        status: 503,
        json: { error: { code: 'unavailable', message: '数据库不可用' } },
      }),
    '/api/v1/squad/profiles': (route) => route.fulfill({ json: { items: [] } }),
    '/api/v1/saves/1/user-club': (route) =>
      route.fulfill({ json: { club: null, source_label: null, confidence: null, assignment_source: null } }),
    '/api/v1/clubs/search': (route) => route.fulfill({ json: { items: [], total: 0 } }),
  })

  await open(page, '/squad')
  await expect(page.getByText('阵容数据加载失败')).toBeVisible()
  await expect(page.getByText(/unavailable/)).toBeVisible()
  await expect(page.getByRole('button', { name: '重试' })).toBeVisible()
})

test('状态 D · Filtered Empty：引援无候选时列出条件事实并可放宽重试', async ({ page }) => {
  await mockApi(page, {
    '/api/v1/recruitment/search': (route) =>
      route.fulfill({
        json: {
          items: [],
          total: 0,
          grade_rules: '覆盖率低于 60% 记为数据不足',
          criteria: {},
          data_gaps: ['缺少工资字段'],
          algorithm_version: 'test',
        },
      }),
    '/api/v1/recruitment/hidden-value': (route) =>
      route.fulfill({
        json: {
          items: [],
          total: 0,
          rules: { evaluated: [], unavailable: [] },
          method: '',
          algorithm_version: 'test',
        },
      }),
    '/api/v1/recruitment/shortlists': (route) => route.fulfill({ json: { items: [] } }),
  })

  await open(page, '/recruitment')
  const state = page.locator('.empty-state').filter({ hasText: '没有符合当前条件的候选' })
  await expect(state).toBeVisible()
  await expect(state.locator('.empty-state__facts')).toContainText('评分缺口')
  await expect(state.locator('.empty-state__facts')).toContainText('1 项')
  await expect(page.getByRole('button', { name: '放宽条件并重试' })).toBeVisible()
})

test('状态 B · No Data：转会情报说明未完成交易与未知金额口径', async ({ page }) => {
  await mockApi(page, {
    '/api/v1/transfers': (route) =>
      route.fulfill({ json: { items: [], total: 0, coverage: {} } }),
    '/api/v1/transfers/stats': (route) =>
      route.fulfill({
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
          excluded: { incomplete: 2, non_completed: 3 },
          warnings: [],
        },
      }),
    '/api/v1/alerts': (route) => route.fulfill({ json: { items: [], total: 0 } }),
  })

  await open(page, '/transfers')
  const state = page.locator('.empty-state').filter({ hasText: '还没有可观测的成交' })
  await expect(state).toBeVisible({ timeout: 10_000 })
  await expect(state).toContainText('金额未知')
  await expect(state.locator('.empty-state__facts')).toContainText('已排除非完成')
  await expect(page.getByRole('button', { name: '去游戏数据' })).toBeVisible()
})
