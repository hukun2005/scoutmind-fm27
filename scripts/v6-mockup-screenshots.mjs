/**
 * 生成 V6 大标签页设计效果图（1440×900，2x）。
 * 用法：node scripts/v6-mockup-screenshots.mjs
 */
import { createRequire } from 'node:module'
import { mkdirSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const root = resolve(import.meta.dirname, '..')
const require = createRequire(resolve(root, 'frontend/package.json'))
const { chromium } = require('playwright')
const outDir = resolve(root, 'docs/v6/mockups')
mkdirSync(outDir, { recursive: true })

const html = readFileSync(resolve(outDir, 'mockups.html'), 'utf8')
const screens = [
  ['players', '球员中心'],
  ['squad', '阵容与发展'],
  ['recruitment', '球探与引援'],
  ['transfers', '转会情报'],
  ['data', '数据中心'],
  ['settings', '设置'],
]

const browser = await chromium.launch()
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, locale: 'zh-CN' })
await page.setContent(html, { waitUntil: 'load' })

for (const [name, label] of screens) {
  await page.evaluate((screen) => window.showScreen(screen), name)
  await page.waitForTimeout(200)
  const screen = await page.$('#screen')
  const file = resolve(outDir, `${name}.png`)
  await screen.screenshot({ path: file })
  console.log(`captured ${label} → ${file}`)
}

await browser.close()
