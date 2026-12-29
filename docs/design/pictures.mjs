/** Takes the pictures of the design documents from their pages in pictures/: node pictures.mjs */
import { readdirSync } from 'node:fs'
import { createRequire } from 'node:module'

const { chromium } = createRequire(new URL('../manual/', import.meta.url))('playwright')
const here = new URL('pictures/', import.meta.url)
const browser = await chromium.launch()
const page = await (await browser.newContext({ viewport: { width: 1600, height: 900 }, deviceScaleFactor: 2 })).newPage()
for (const name of readdirSync(here).filter((x) => x.endsWith('.html'))) {
  await page.goto(new URL(name, here).href)
  await page.evaluate(() => document.fonts.ready)
  const full = await page.evaluate(() => [...document.querySelectorAll('.box, .step')].filter((x) => x.scrollHeight > x.clientHeight || x.scrollWidth > x.clientWidth).map((x) => x.textContent))
  if (full.length) throw new Error(`${name}: no room for ${full.join(', ')}`)
  await page.locator('body').screenshot({ path: new URL(name.replace('.html', '.png'), here).pathname })
  console.log(name)
}
await browser.close()
