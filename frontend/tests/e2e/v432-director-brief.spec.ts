import { test, expect, type Page } from '@playwright/test'

const brief = {
  save_id: 1,
  generated_at: '2026-11-30T02:00:00',
  algorithm_version: 'director-brief-1',
  context_version: 'a'.repeat(64),
  data_version: 'b'.repeat(64),
  context: {
    club: { id: 1, name: 'Northbridge United', league: 'Premier League' },
    manager: { name: 'Zhang San', identity_state: 'VERIFIED' },
    season: '2026/27',
    game_date: '2026-11-01',
    diagnostics: { has_baseline: true, stale: false, last_analyzed_at: '2026-11-01T09:00:00' },
  },
  sections: [
    { key: 'situation', title: '当前球队情况', confidence: 'high', items: [{ label: '当前俱乐部', detail: 'Northbridge United', evidence: ['club_context'], confidence: 'high' }], gaps: [] },
    { key: 'problems', title: '最重要的三个问题', confidence: 'medium', items: [{ label: 'ST：危险', detail: '补强前锋', evidence: ['position_depth'], confidence: 'medium' }], gaps: [] },
    { key: 'actions', title: '最优先的三个行动', confidence: 'medium', items: [{ label: '补强 ST', detail: '寻找即战力', evidence: ['squad_overview'], confidence: 'medium' }], gaps: [] },
    { key: 'recruitment', title: '转会需求', confidence: 'medium', items: [], gaps: ['预算未提供'] },
    { key: 'contract_finance', title: '合同和财务风险', confidence: 'medium', items: [{ label: '合同到期风险', detail: '2 人 6 个月内到期', evidence: ['contract_monitoring'], confidence: 'high' }], gaps: [] },
    { key: 'development', title: '值得培养的球员', confidence: 'low', items: [], gaps: ['至少需要两个观测点'] },
    { key: 'market', title: '值得关注的市场机会', confidence: 'none', items: [], gaps: ['尚未运行转会雷达扫描'] },
    { key: 'avoid', title: '暂时不建议采取的行动', confidence: 'high', items: [{ label: '不要自动报价', detail: 'AI 只给方案', evidence: ['director_brief'], confidence: 'high' }], gaps: [] },
    { key: 'data_trust', title: '数据可信度和缺失信息', confidence: 'medium', items: [{ label: '身价', detail: 'unknown；覆盖 0/25', evidence: ['FM27 导出字段'], confidence: 'low' }], gaps: ['伤病未知'] },
  ],
  confidence: 'medium',
  warnings: ['没有可信游戏日期时，依赖时间的结论仅供参考'],
  note: '结论基于当前存档可读数据；未知字段保持未知。',
}

async function mock(page: Page): Promise<void> {
  await page.addInitScript(() => {
    window.localStorage.clear()
    window.localStorage.setItem('scoutmind.onboardingDismissed', '1')
  })
  await page.route('**/api/v1/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path.endsWith('/meta/bootstrap')) {
      return route.fulfill({ json: { version: '4.3.2', demo_mode: false, features: {} } })
    }
    if (path.endsWith('/director/brief')) return route.fulfill({ json: brief })
    if (path.endsWith('/agent/director/context')) {
      return route.fulfill({
        json: { club: { id: 1, name: 'Northbridge United' }, data_completeness: 0.8, data_updated_at: '2026-11-01T09:00:00', counts: {}, missing_fields: [] },
      })
    }
    return route.fulfill({ json: {} })
  })
}

test('九段式总监简报：九个部分全部渲染，缺失信息可见', async ({ page }) => {
  await mock(page)
  await page.goto('/director')

  await expect(page.getByRole('heading', { name: '九段式总监简报' })).toBeVisible()
  for (const title of brief.sections.map((section) => section.title)) {
    await expect(page.getByRole('heading', { name: title })).toBeVisible()
  }
  await expect(page.getByText('预算未提供')).toBeVisible()
  await expect(page.getByText('尚未运行转会雷达扫描')).toBeVisible()
  await expect(page.getByText('查看依据').first()).toBeVisible()
})
