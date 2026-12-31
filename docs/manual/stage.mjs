/** What the scenes are made with. */
import { WEB } from './app.mjs'

/** Waits until nothing is loading any more. A closed dialog can still have a spinner, which nobody sees. */
export async function settle(page) {
  await page.evaluate(() => document.fonts.ready)
  await page.waitForLoadState('networkidle').catch(() => {}) // the page asks for news now and then
  // Who needs an answer of the AI waits for it. One picture shows the waiting.
  await page.waitForFunction(() => ![...document.querySelectorAll('.spinner')].some((x) => x.getClientRects().length && !x.closest('.ai-waiting')), null, { polling: 200, timeout: 60_000 })
  await page.waitForTimeout(350)
  // Else the message of a page that has failed would be a picture of the manual. The reason is in the log.
  const failed = await page.evaluate(() => [...document.querySelectorAll('.center details pre')].find((x) => x.parentElement.parentElement.innerText.includes('could not be shown'))?.textContent)
  if (failed) throw new Error(`The page has failed. ${failed.replaceAll('\n', ' ')}`)
}

/** Texts with 13px and the weight 500. The font closes the gap below the dot there on Windows, so an i looks like an I. The pictures do not show it, because they are twice as large. */
export const closedDots = (page) => page.evaluate(() => {
  const found = new Set()
  const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  while (texts.nextNode()) {
    const text = texts.currentNode.data.trim()
    const element = texts.currentNode.parentElement
    if (!/\p{L}/u.test(text) || !element.getClientRects().length) continue
    const { fontFamily, fontSize, fontWeight } = getComputedStyle(element)
    if (Math.round(parseFloat(fontSize)) !== 13 || fontWeight !== '500' || !fontFamily.includes('Barlow')) continue
    const names = [element.parentElement, element].map((x) => [x.localName, ...x.classList].join('.'))
    found.add(`${names.join(' > ')}: ${text.slice(0, 40)}`)
  }
  return [...found]
})

/** The space around some elements, for a picture that shows only them. */
async function around(page, selectors, edge = 12) {
  const boxes = []
  for (const x of [selectors].flat()) boxes.push(await (typeof x === 'string' ? page.locator(x).first() : x).boundingBox())
  const { width, height } = page.viewportSize()
  const left = Math.max(Math.min(...boxes.map((b) => b.x)) - edge, 0)
  const top = Math.max(Math.min(...boxes.map((b) => b.y)) - edge, 0)
  const right = Math.min(Math.max(...boxes.map((b) => b.x + b.width)) + edge, width)
  const bottom = Math.min(Math.max(...boxes.map((b) => b.y + b.height)) + edge, height)
  return { clip: { x: left, y: top, width: right - left, height: bottom - top } }
}

/** `asking`: a question to the assistant, as it was when the assistant had asked back. `conflicts`: two rules that did not fit together */
export function tools(page, { ids, spaces, asking, conflicts }) {
  const size = (width, height) => page.setViewportSize({ width, height })

  /** `working`: what the assistant does, by the name of the recording. `asks`: the question “What was it?” */
  async function files(space = 'drives', { working = {}, asks = null } = {}) {
    await page.route('**/knowledge/ask-back', (route) => route.fulfill({ json: asks }))
    await page.addInitScript((id) => localStorage.setItem('workspace', id), spaces[space] ?? space)
    // Answers that nobody has confirmed are in the list too. The overview of the knowledge shows them, and here they would be in each picture.
    await page.route(/\/api\/v1\/measurements(\?.*)?$/, async (route) => {
      if (route.request().method() !== 'GET') return route.fallback()
      const response = await route.fetch()
      const rows = await response.json()
      return route.fulfill({ response, json: Array.isArray(rows) ? rows.map((x) => ({ ...x, unconfirmed: 0, working: working[x.filename] ?? [] })) : rows })
    })
    await page.goto(WEB)
    await page.waitForSelector('.file-table, .first-file')
    await settle(page)
  }

  /**
   * Opens a recording with these signals. `lanes` has the names of the signals of each lane, also as Message.Signal.
   * Times are in seconds. `panels` are as in a saved display, see features/workspace/panels.ts.
   */
  async function open(name, { lanes = [], view, p1, p2, select, bottom, panels = {}, list = true, stacked, weights, known = false, better = false } = {}) {
    // The known problems are above the graph of one drive. Only their own picture shows them.
    await page.route('**/knowledge/ask-back', (route) => route.fulfill({ json: null }))
    if (!known) await page.route('**/knowledge/found/*', (route) => route.fulfill({ json: { checking: false, found: [] } }))
    // The same for newer versions of its DBC files.
    if (!better) await page.route('**/databases/fitting*', async (route) => {
      const response = await route.fetch().catch(() => null) // the page is closed
      if (response) await route.fulfill({ response, json: { ...(await response.json()), replacements: [] } })
    })
    await page.goto(`${WEB}/#/m/${ids[name]}`)
    await page.waitForSelector('.workspace')
    await page.waitForFunction(async (id) => {
      const { queryClient } = await import('/src/api/queryClient.ts')
      return queryClient.getQueryData(['channels', id]) !== undefined
    }, ids[name], { polling: 200, timeout: 60_000 })
    await settle(page)
    const missing = await page.evaluate(async ({ id, lanes, view, p1, p2, select, bottom, panels, list, stacked, weights }) => {
      const at = (path) => import(`/src/features/${path}.ts`)
      const { queryClient } = await import('/src/api/queryClient.ts')
      const { useWorkspace } = await at('workspace/store')
      const { useLayout } = await at('workspace/shortcuts')
      const { applyPanels } = await at('workspace/panels')
      const groups = queryClient.getQueryData(['channels', id])
      const s = useWorkspace.getState
      s().clear()
      // The recording opens as another scene has left it, in an order that is never the same: back to a new one.
      ;(await at('trace/state')).resetTrace()
      ;(await at('analysis/bus')).resetBus()
      ;(await at('analysis/diagnostics')).resetDiagnostics()
      ;(await at('analysis/events')).resetEvents()
      ;(await at('analysis/xy')).resetXy()
      ;(await at('analysis/values')).resetValues()
      useLayout.setState({ pins: [] })
      const gone = []
      const find = (text) => {
        const dot = text.indexOf('.')
        const [group, name] = dot < 0 ? [null, text] : [text.slice(0, dot), text.slice(dot + 1)]
        for (const g of groups) if (!group || g.name === group) for (const signal of g.signals) if (signal.name === name) return { signal, group: g }
        gone.push(text)
      }
      const ref = (text) => { const x = text && find(text); return x ? { name: x.signal.name, group: x.group.name, source: x.group.source } : null }
      for (const lane of lanes) {
        let pane
        for (const text of [lane].flat()) {
          const x = find(text)
          if (!x) continue
          s().add(x.signal, x.group, pane)
          pane ??= s().panes.at(-1).id
        }
      }
      weights?.forEach((w, i) => s().resizePane(s().panes[i].id, w))
      const full = s().full
      if (full) {
        // Else as the recording was left, by another scene.
        s().setView(view ? { start: view[0] * 1e9, end: view[1] * 1e9 } : full)
        s().setProbeCount(p2 !== undefined ? 2 : p1 !== undefined ? 1 : 0)
        if (p2 !== undefined) s().setProbe('p2', p2 * 1e9)
        if (p1 !== undefined) s().setProbe('p1', p1 * 1e9)
      }
      s().select(null)
      for (const text of [select ?? []].flat()) s().select(find(text).signal.id, true)
      const named = structuredClone(panels)
      for (const c of named.events?.conditions ?? []) c.signal = ref(c.signal)
      for (const key of ['histogram', 'spectrum']) if (named[key]) named[key].signal = ref(named[key].signal)
      if (named.xy) Object.assign(named.xy, { x: ref(named.xy.x), y: ref(named.xy.y) })
      if (named.table) named.table.rowsOf = ref(named.table.rowsOf)
      gone.push(...applyPanels({ ...named, bottom: bottom ?? null }, groups))
      useWorkspace.setState({ removed: [] }) // also hides the message about them
      useLayout.setState({ list, notice: null, toast: null })
      if (stacked) (await at('graph/scaling')).stackSignals()
      return gone
    }, { id: ids[name], lanes, view, p1, p2, select, bottom, panels, list, stacked, weights })
    if (missing.length) throw new Error(`${name} has no ${missing.join(', ')}`)
    await settle(page)
  }

  /** Changes something inside the page: gets the functions and stores of a file in frontend/src. */
  const inside = (path, change, data) => page.evaluate(async ({ path, change, data }) => {
    // eslint-disable-next-line no-eval -- only our own scenes come here
    await (0, eval)(change)(await import(`/src/${path}.ts`), data)
  }, { path, change: String(change), data })

  const button = (name, exact = true) => page.getByRole('button', { name, exact })
  return { page, ids, spaces, asking, conflicts, size, files, open, inside, button, settle: () => settle(page), settleIn: settle, around: (selectors, edge) => around(page, selectors, edge), aroundIn: around, dialog: (edge = 0) => around(page, 'dialog[open]', edge) }
}
