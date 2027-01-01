/**
 * Takes the pictures of the manual: node pictures.mjs [names of pictures]
 *
 * Without names it starts from nothing and takes all of them. With names it uses what the last run has left in
 * build/work, which is quicker while a scene is changed.
 */
import { existsSync, mkdirSync, readFileSync, rmSync } from 'node:fs'
import { createRequire } from 'node:module'
import { availableParallelism } from 'node:os'
import { join } from 'node:path'
import { BUILD, JIRA, start, WORK } from './app.mjs'
import { SCENES } from './scenes.mjs'
import { ask, JIRA_TOKEN, setup, signIn } from './setup.mjs'
import { closedDots, settle, tools } from './stage.mjs'

const { chromium } = createRequire(import.meta.url)('playwright')
const PICTURES = join(BUILD, 'pictures')
const AT_ONCE = Math.max(Math.min(availableParallelism() - 1, 4), 1)
const SIZE = { width: 1240, height: 780 }

const wanted = process.argv.slice(2)
const unknown = wanted.filter((x) => !SCENES[x])
if (unknown.length) throw new Error(`There is no picture ${unknown.join(', ')}. Known are ${Object.keys(SCENES).join(', ')}`)

const known = join(WORK, 'setup.json')
const again = wanted.length > 0 && existsSync(known)
if (!again) rmSync(WORK, { recursive: true, force: true })
if (!wanted.length) rmSync(PICTURES, { recursive: true, force: true })
mkdirSync(WORK, { recursive: true })
mkdirSync(PICTURES, { recursive: true })

const time = Date.now()
const since = () => `${((Date.now() - time) / 1000).toFixed(0)} s`
const stop = await start(WORK)
const failed = []
const closed = new Set()
let browser
try {
  browser = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] })
  const person = async (name) => {
    const context = await browser.newContext({ viewport: SIZE, deviceScaleFactor: 2, reducedMotion: 'reduce', locale: 'en-GB', timezoneId: 'UTC', colorScheme: 'light' })
    context.setDefaultTimeout(30_000)
    const page = await context.newPage()
    await signIn(page, name)
    // The stand-in for the AI needs no token. With an own one, the server could not answer by itself.
    if (name === 'Ann Example') await ask(context, 'PUT', '/ai/token/used', { used: false })
    if (name === 'Ann Example') await ask(context, 'PUT', '/tokens', { service: 'jira', address: JIRA, token: JIRA_TOKEN })
    return { context, page }
  }
  const ann = await person('Ann Example')
  if (!again) {
    const bob = await person('Bob Example')
    await setup(WORK, ann.context, bob.context, ann.page)
    await bob.context.close()
    console.log(`The recordings are ready after ${since()}`)
  }
  const about = JSON.parse(readFileSync(known, 'utf8'))
  // Several at the same time, each in a browser of its own: they remember the workspace and the dashboard.
  const waiting = Object.entries(SCENES).filter(([name]) => !wanted.length || wanted.includes(name))
  const work = async ({ context, page }) => {
    for (let next = waiting.shift(); next; next = waiting.shift()) {
      const [name, scene, again] = next
      // Each one begins with the same page and size, whatever the one before has left open.
      await page.close()
      page = await context.newPage()
      await page.setViewportSize(SIZE)
      try {
        const { page: shown = page, ...part } = (await scene(tools(page, about))) ?? {}
        await settle(shown)
        for (const x of await closedDots(shown)) closed.add(`${name}: ${x}`)
        await shown.screenshot({ path: join(PICTURES, `${name}.png`), animations: 'disabled', caret: 'hide', ...part })
        console.log(`${name} (${since()})`)
      } catch (e) {
        // A computer that is busy can be too slow for one. Who fails twice is wrong.
        if (!again) {
          waiting.push([name, scene, true])
          console.log(`${name} is tried again: ${e.message.split("\n")[0]}`)
          continue
        }
        failed.push(name)
        console.error(`${name} failed: ${e.message}`)
        await page.screenshot({ path: join(WORK, `failed-${name}.png`) }).catch(() => {})
      }
    }
  }
  const others = Math.min(waiting.length, AT_ONCE) - 1
  await Promise.all([ann, ...(await Promise.all(Array.from({ length: others }, () => person('Ann Example'))))].map(work))
} finally {
  await browser?.close()
  stop()
}
if (failed.length) {
  console.error(`${failed.length} pictures are missing: ${failed.join(', ')}. When a feature has changed, change its scene in scenes.mjs and its text in manual.md.`)
  process.exit(1)
}
if (closed.size) {
  console.error(`An i looks like an I in these texts on Windows, because they have 13px and the weight 500. Use the weight 400 or 600, or 14px:\n${[...closed].join('\n')}`)
  process.exit(1)
}
