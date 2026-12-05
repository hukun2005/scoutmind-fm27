import { test, expect, type Page } from '@playwright/test'

/**
 * UIUX 2.0 主题一致性契约：
 *   - 设计令牌为 Elite Football Intelligence（品牌蓝 #3478F6、画布 #F5F7FA、深色主导航 #14243A）；
 *   - 侧栏为深色导航，顶栏与内容区为浅色表面；
 *   - 除首页英雄区与主导航外，全部路由不出现意外的深色背景块；
 *   - 下拉浮层保持浅色。
 *
 * 接口使用本地 mock，只验证视觉契约，不依赖后端与真实 FM27 数据。
 */

const meta = {
  product: 'ScoutMind',
  version: '5.0.0',
  demo_mode: false,
  auth_required: false,
  active_save_id: 1,
  saves: [],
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

const ROUTES = [
  '/',
  '/players',
  '/players/12',
  '/compare',
  '/watchlist',
  '/squad',
  '/scouting',
  '/recruitment',
  '/development',
  '/performance',
  '/transfers',
  '/agent',
  '/director',
  '/transfer-director',
  '/identity',
  '/identity-center',
  '/save-identity',
  '/unresolved',
  '/data',
  '/governance',
  '/settings',
]

async function mockApi(page: Page): Promise<void> {
  await page.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname
    const json = (body: unknown) => route.fulfill({ json: body })

    if (path.endsWith('/meta/bootstrap')) return json(meta)
    if (path.endsWith('/players')) return json({ items: [], total: 0, coverage: {} })
    if (path.endsWith('/transfers')) return json({ items: [], total: 0 })
    if (path.endsWith('/imports')) return json({ items: [], total: 0, limit: 5, offset: 0 })
    if (path.endsWith('/clubs/search')) return json({ items: [], total: 0 })
    return json({})
  })
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => window.localStorage.clear())
  await mockApi(page)
})

test('设计令牌为 V6：品牌蓝 #3478F6、深海军蓝导航 #142D4B 与 #F2F6FC 画布', async ({ page }) => {
  await page.goto('/')

  const tokens = await page.evaluate(() => {
    const style = getComputedStyle(document.documentElement)
    return {
      accent: style.getPropertyValue('--sm-accent-blue').trim(),
      bg: style.getPropertyValue('--sm-bg-primary').trim(),
      text: style.getPropertyValue('--sm-text-primary').trim(),
      border: style.getPropertyValue('--sm-border-subtle').trim(),
      danger: style.getPropertyValue('--sm-status-danger').trim(),
      nav: style.getPropertyValue('--sm-nav-bg').trim(),
      colorScheme: style.colorScheme,
    }
  })

  expect(tokens.accent).toBe('#3478f6')
  expect(tokens.bg).toBe('#f2f6fc')
  expect(tokens.text).toBe('#172b4d')
  expect(tokens.border).toBe('#e4ebf4')
  expect(tokens.danger).toBe('#d94b4b')
  expect(tokens.nav).toBe('#142d4b')
  expect(tokens.colorScheme).toContain('light')
})

test('应用外壳：深色主导航 + 白色顶栏 + 浅蓝灰画布', async ({ page }) => {
  await page.goto('/')

  const body = await page.evaluate(() => getComputedStyle(document.body).backgroundColor)
  expect(body).toBe('rgb(242, 246, 252)')

  await expect(page.locator('.sidebar')).toHaveCSS('background-color', 'rgb(20, 45, 75)')
  await expect(page.locator('.topbar')).toHaveCSS('background-color', 'rgb(255, 255, 255)')
})

test('用户菜单浮层为浅色，不出现深色下拉', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: '用户菜单' }).click()

  const menu = page.locator('.el-dropdown-menu')
  await expect(menu).toBeVisible()
  await expect(menu).toHaveCSS('background-color', 'rgb(255, 255, 255)')
})

test('内容区不出现意外的深色背景块（导航与首页英雄区除外）', async ({ page }) => {
  for (const path of ROUTES) {
    await page.goto(path)
    await page.waitForTimeout(120)

    const darkBlocks = await page.evaluate(() => {
      const parse = (value: string): [number, number, number, number] | null => {
        const match = value.match(/rgba?\(\s*(\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?/)
        if (!match) return null
        const alpha = match[4] === undefined ? 1 : Number(match[4])
        return [Number(match[1]), Number(match[2]), Number(match[3]), alpha]
      }
      const offenders: string[] = []
      const root = document.querySelector('.content')
      if (!root) return ['missing .content']
      root.querySelectorAll('*').forEach((node) => {
        const element = node as HTMLElement
        // 首页英雄区是唯一允许的深色内容块（data-dark-surface 显式声明）。
        if (element.closest('[data-dark-surface]')) return
        const rect = element.getBoundingClientRect()
        if (rect.width < 24 || rect.height < 24) return
        const style = getComputedStyle(element)
        // 渐变文字用深色 background 裁剪到文字，不是深色面板。
        if (style.backgroundClip === 'text' || style.webkitBackgroundClip === 'text') return
        const rgba = parse(style.backgroundColor)
        if (!rgba) return
        const [r, g, b, alpha] = rgba
        if (alpha < 0.2) return
        if (r < 70 && g < 70 && b < 70) {
          offenders.push(`${element.className || element.tagName} rgb(${r},${g},${b})`)
        }
      })
      return offenders.slice(0, 5)
    })

    expect(darkBlocks, `路由 ${path} 出现深色背景块：${darkBlocks.join(' | ')}`).toEqual([])
  }
})
