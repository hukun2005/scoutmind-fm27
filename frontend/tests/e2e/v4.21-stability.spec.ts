import { test, expect, type Page } from '@playwright/test'

/**
 * V4.2.1 P2 请求稳定性契约。
 *
 * - 取消旧请求不能被展示为「后端离线」；
 * - 过期响应不能覆盖新筛选结果；
 * - 单个接口失败不能拖垮整页。
 *
 * 全部接口本地 mock，不依赖真实后端。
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

const overview = {
  total_snapshots: 120,
  unique_game_dates: 2,
  canonical_groups: 60,
  resolved_auto: 30,
  resolved_manual: 0,
  needs_review: 30,
  excluded: 0,
  quality_anomalies: 0,
  conflict_types: [{ type: 'ability_changed', count: 12 }],
}

const staleItem = {
  id: 1,
  player_name: '过期球员',
  player_uid: 'UID-1',
  game_date: '2026-07-01',
  snapshot_count: 2,
  conflict_types: ['ability_changed'],
  status: 'needs_review',
  reason: '能力变化',
}

const freshItem = {
  id: 2,
  player_name: '最新球员',
  player_uid: 'UID-2',
  game_date: '2026-07-02',
  snapshot_count: 2,
  conflict_types: ['contract_changed'],
  status: 'needs_review',
  reason: '合同变化',
}

async function mockBootstrap(page: Page): Promise<void> {
  await page.route('**/api/v1/meta/bootstrap', (route) => route.fulfill({ json: meta }))
}

async function openGovernance(page: Page): Promise<void> {
  await page.addInitScript(() => {
    window.localStorage.clear()
    window.localStorage.setItem('scoutmind.onboardingDismissed', '1')
  })
  await page.goto('/governance')
}

test('取消旧请求不显示「无法连接后端」，过期响应不覆盖新筛选', async ({ page }) => {
  await mockBootstrap(page)
  await page.route('**/api/v1/data-quality/governance/overview', (route) => route.fulfill({ json: overview }))
  await page.route('**/api/v1/data-quality/canonical/review-queue**', async (route, request) => {
    const url = new URL(request.url())
    const player = url.searchParams.get('player') || ''
    if (player) {
      // 新筛选：立即返回
      await route.fulfill({ json: { items: [freshItem], total: 1 } })
      return
    }
    // 首次请求：故意延迟，模拟慢查询；此时用户已切换筛选，请求会被取消
    await new Promise((resolve) => setTimeout(resolve, 1500))
    await route.fulfill({ json: { items: [staleItem], total: 1 } }).catch(() => undefined)
  })

  await openGovernance(page)
  await page.waitForRequest((request) => request.url().includes('/canonical/review-queue'))
  await page.getByPlaceholder('球员姓名 / UID').fill('fresh')
  await page.getByPlaceholder('球员姓名 / UID').press('Enter')

  await expect(page.getByText('最新球员')).toBeVisible()
  // 等待被取消的旧请求真正结束后，确认它既没有覆盖结果，也没有触发离线提示
  await page.waitForTimeout(2000)
  await expect(page.getByText('最新球员')).toBeVisible()
  await expect(page.getByText('过期球员')).toHaveCount(0)
  await expect(page.getByText('无法连接后端')).toHaveCount(0)
  await expect(page.getByText('请先启动后端')).toHaveCount(0)
})

test('概览失败只影响概览区块，队列仍可用', async ({ page }) => {
  await mockBootstrap(page)
  await page.route('**/api/v1/data-quality/governance/overview', (route) =>
    route.fulfill({ status: 500, json: { error: { code: 'http_error', message: '概览暂时不可用' } } }),
  )
  await page.route('**/api/v1/data-quality/canonical/review-queue**', (route) =>
    route.fulfill({ json: { items: [freshItem], total: 1 } }),
  )

  await openGovernance(page)
  await expect(page.getByText('治理概览加载失败')).toBeVisible()
  await expect(page.getByText('最新球员')).toBeVisible()
  await expect(page.getByText('无法连接后端')).toHaveCount(0)
})

test('页面离开时中止未完成请求，不产生离线提示', async ({ page }) => {
  await mockBootstrap(page)
  await page.route('**/api/v1/data-quality/governance/overview', (route) => route.fulfill({ json: overview }))
  await page.route('**/api/v1/data-quality/canonical/review-queue**', async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 1500))
    await route.fulfill({ json: { items: [staleItem], total: 1 } }).catch(() => undefined)
  })

  await openGovernance(page)
  await page.waitForRequest((request) => request.url().includes('/canonical/review-queue'))
  await page.goto('/players')
  await page.waitForTimeout(2000)
  await expect(page.getByText('无法连接后端')).toHaveCount(0)
})
