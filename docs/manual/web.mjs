/**
 * Makes the pictures of the manual inside of the tool: small files in docs/manual/pictures, which are committed, because
 * the server that builds the web pages cannot take them itself.
 *
 *   node web.mjs            all pictures of the manual, and removes those that it does not show any more
 *   node web.mjs trace …    only these
 */
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { chromium } from 'playwright'
import { BUILD } from './app.mjs'

const TO = join(import.meta.dirname, 'pictures')
const LIST = join(TO, 'sizes.json')
const shown = [...readFileSync(join(import.meta.dirname, 'manual.md'), 'utf8').matchAll(/\]\(([\w-]+)\.png\)/g)].map((m) => m[1])
const wanted = process.argv.slice(2)
const unknown = wanted.filter((x) => !shown.includes(x))
if (unknown.length) throw new Error(`The manual does not show ${unknown.join(', ')}`)

mkdirSync(TO, { recursive: true })
const sizes = existsSync(LIST) ? JSON.parse(readFileSync(LIST, 'utf8')) : {}
for (const file of readdirSync(TO)) if (file.endsWith('.webp') && !shown.includes(file.slice(0, -5))) rmSync(join(TO, file))

const browser = await chromium.launch()
const page = await browser.newPage()
let bytes = 0
for (const name of wanted.length ? wanted : shown) {
  const png = readFileSync(join(BUILD, 'pictures', `${name}.png`)).toString('base64')
  const { webp, size } = await page.evaluate(async (png) => {
    const img = new Image()
    img.src = `data:image/png;base64,${png}`
    await img.decode()
    const canvas = Object.assign(document.createElement('canvas'), { width: img.width, height: img.height })
    canvas.getContext('2d').drawImage(img, 0, 0)
    return { webp: canvas.toDataURL('image/webp', 0.8).split(',')[1], size: [img.width / 2, img.height / 2].map(Math.round) } // two points for each pixel
  }, png)
  const file = Buffer.from(webp, 'base64')
  bytes += file.length
  writeFileSync(join(TO, `${name}.webp`), file)
  sizes[name] = size
}
await browser.close()
writeFileSync(LIST, `{\n${shown.filter((x) => sizes[x]).sort().map((x) => `  "${x}": [${sizes[x].join(', ')}]`).join(',\n')}\n}\n`)
console.log(`${wanted.length || shown.length} pictures for the web, ${(bytes / 1e6).toFixed(1)} MB`)
