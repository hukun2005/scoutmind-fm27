import { test, expect, type Page } from '@playwright/test'

/**
 * V4.2.1 P4 AI 决策工作台契约：目标、范围、步骤、事实/推断分离与真实球员跳转。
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
    agent_llm: true,
    watchlist: true,
    transfer_intelligence: true,
  },
  warnings: [],
}

const answer = {
  conclusion: '阵容在中前场厚度不足，建议优先补强一名 23 岁以下的前锋。',
  sections: [
    { key: 'squad', title: '阵容事实', bullets: ['一线队 18 人', '前锋 2 人'], reliability: 'fact' },
    { key: 'fit', title: '适配推断', bullets: ['需要能踢双前锋的机动型'], reliability: 'inference' },
  ],
  sample_size: 18,
  filters: { position: 'ST', max_age: 23 },
  evidence: [{ type: 'table', label: 'squad_overview', value: '18 人' }],
  disclaimers: ['结论是决策辅助，不是游戏内真实报价或官方市场价格。'],
  confidence: 'medium',
  data_gaps: ['缺少合同到期日'],
  mode: 'rules',
  reliability: {
    facts: ['一线队 18 人'],
    computed: ['前锋缺口 1 人'],
    inferences: ['需要机动型前锋'],
    unavailable: ['合同到期日'],
  },
  citations: [{ tool: 'squad_overview', arguments: {}, summary: '读取一线队阵容', warnings: [] }],
  player_cards: [
    {
      instance_id: 12,
      name: 'Mario Bianchi',
      age: 22,
      position: 'ST',
      club: 'Northbridge United',
      ca: 145,
      pa: 172,
      market_value: 35_000_000,
      source_tool: 'recruitment_search',
    },
  ],
}

const messages = {
  items: [
    { id: 1, role: 'user', content: '帮我分析目前球队阵容，哪些位置需要补强？', created_at: '2026-11-26T10:00:00Z', tool_calls: [], answer: null },
    {
      id: 2,
      role: 'assistant',
      content: '分析完成',
      created_at: '2026-11-26T10:00:01Z',
      tool_calls: [{ name: 'squad_overview', arguments: {}, result_summary: '读取一线队阵容' }],
      answer,
    },
  ],
}

async function mock(page: Page): Promise<void> {
  await page.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname
    const method = route.request().method()
    if (path.endsWith('/meta/bootstrap')) return route.fulfill({ json: meta })
    if (path.endsWith('/agent/conversations') && method === 'GET') {
      return route.fulfill({ json: { items: [{ id: 1, title: '球探问答', created_at: '2026-11-26T10:00:00Z', message_count: 2 }], total: 1 } })
    }
    if (/\/agent\/conversations\/\d+\/messages$/.test(path)) {
      if (method === 'POST') {
        await new Promise((resolve) => setTimeout(resolve, 900))
        return route.fulfill({ status: 201, json: { message_id: 2, mode: 'rules', answer, tool_calls: [] } })
      }
      return route.fulfill({ json: messages })
    }
    return route.fulfill({ json: {} })
  })
  await page.addInitScript(() => {
    window.localStorage.clear()
    window.localStorage.setItem('scoutmind.onboardingDismissed', '1')
  })
}

test('回答先说明分析目标与范围，并区分事实与推断', async ({ page }) => {
  await mock(page)
  await page.goto('/agent')

  await expect(page.getByText('分析目标与范围').first()).toBeVisible()
  await expect(page.getByText('帮我分析目前球队阵容，哪些位置需要补强？').first()).toBeVisible()
  await expect(page.getByText('业务工具 1 个')).toBeVisible()
  await expect(page.getByText('数据缺口 1 项')).toBeVisible()
  await expect(page.getByText('数据库事实').first()).toBeVisible()
  await expect(page.getByText('AI 推断').first()).toBeVisible()
  await expect(page.getByText('无法获得').first()).toBeVisible()
  await expect(page.getByText(/AI 不决定最终报价金额/)).toBeVisible()
})

test('推荐球员可跳转到真实球员档案', async ({ page }) => {
  await mock(page)
  await page.goto('/agent')
  await expect(page.getByText('Mario Bianchi')).toBeVisible()
  await page.getByRole('button', { name: '查看详情' }).first().click()
  await expect(page).toHaveURL(/\/players\/12$/)
})

test('提问进行中显示分析步骤', async ({ page }) => {
  await mock(page)
  await page.goto('/agent')
  await page.getByRole('button', { name: '帮我分析目前球队阵容。' }).first().click()
  const steps = page.getByTestId('agent-steps')
  await expect(steps).toBeVisible()
  await expect(steps.getByText('读取本存档真实数据')).toBeVisible()
  await expect(steps.getByText('执行业务工具并校验样本')).toBeVisible()
})
