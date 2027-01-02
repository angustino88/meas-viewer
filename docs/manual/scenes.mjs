/**
 * One scene for each picture of the manual. A scene brings the tool into the state that the text describes, and
 * returns what to take: nothing for the whole window, or a part of it. The name of the scene is the name of the file.
 *
 * After a change of the interface: change the scene here, and the text in manual.md.
 */
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { requests } from './requests.mjs'
import { allBills, allCosts, fullTeam, manyPeople, newTeams, notifications, ownUsage, prices, report, serverState, withCosts } from './report.mjs'
import { BUILD, WEB, WORK } from './app.mjs'
import { PLACE_QUESTION, QUESTION, signIn, SOFTWARE, TEST_QUESTION } from './setup.mjs'

/** The lower panel, as high as possible, without the list of signals. */
async function vehicle({ page, open, inside, size, settle, around }, name, second, { view = 'around', large = false, dashboard = false, height = 900, lanes = ['VehicleSpeed'], hidden = [], width = 1240, whole = false, select, before } = {}) {
  await size(width, height)
  await page.addInitScript(([on, big]) => { localStorage.setItem('vehicle-dashboard', on ? 'on' : 'off'); localStorage.setItem('vehicle-dashboard-large', big ? 'on' : 'off') }, [dashboard, large])
  await open(name, { lanes, p1: second, view: [Math.max(second - 15, 0), Math.min(second + 15, 119)], bottom: 'vehicle', list: false, select })
  await inside('features/analysis/vehicle', ({ useVehicle }, state) => useVehicle.setState(state), { view, hidden, whole })
  await higher({ page }, 300)
  const both = page.getByRole('button', { name: 'Side by side' })
  if ((await both.getAttribute('aria-pressed')) === 'true') await both.click() // another picture leaves it on, and then there is no room for the list
  await page.waitForSelector('.vehicle-main canvas')
  await before?.()
  await settle()
  if (view === '3d') await page.waitForTimeout(1500) // the picture is drawn a moment after the data has arrived
  return around('.vehicle', 0)
}
/** Drags the border between the graph and the lower panel to this height. */
async function higher({ page }, y) {
  const box = await page.locator('.separator.horizontal').boundingBox()
  await page.mouse.move(box.x + box.width / 2, box.y + 1)
  await page.mouse.down()
  await page.mouse.move(box.x + box.width / 2, y, { steps: 5 })
  await page.mouse.up()
  await page.mouse.move(2, 2)
}
const condition = (signal, operator, value) => ({ signal, pattern: null, operator, value: String(value) })
const pattern = (pattern, operator, value) => ({ signal: null, pattern, operator, value: String(value) })
const events = (conditions, least = '0', match = 'all') => ({ events: { conditions, match, least, searched: true } })
const layout = ({ inside }, state) => inside('features/workspace/shortcuts', ({ useLayout }, state) => useLayout.setState(state), state)

/** The window with the keys for test benches. The keys are invented. */
async function accessKeys({ page, files, button }) {
  const day = 86_400_000, at = (days) => new Date(Date.now() + days * day).toISOString()
  const key = { ending: 'x7Qe', by: 'Ann Example', mine: true, works: true, used_at: null }
  const keys = [
    { ...key, id: '2', name: 'Brake bench 3', ending: 'k4Tz', created_at: at(-20), expires_at: at(70), used_at: at(-0.01) },
    { ...key, id: '3', name: 'Climate chamber', ending: 'Wm2c', by: 'Jonas Brandt', mine: false, created_at: at(-80), expires_at: at(9), used_at: at(-1.2) },
  ]
  const made = { ...key, id: '1', name: 'Engine bench 1', created_at: at(0), expires_at: at(90), key: 'meadas_an-example-and-not-a-real-key-x7Qe' }
  await page.route('**/workspaces/*/keys', (route) => route.fulfill(route.request().method() === 'POST' ? { status: 201, json: made } : { json: keys }))
  await files('drives')
  await button(/^Share( Whole team)?$/).click()
  await page.getByRole('button', { name: 'Access keys' }).click()
}

/** The dialog that makes a new recording, with some changes in it. */
async function changing(t) {
  await t.open('vehicle', { lanes: ['VehicleSpeed', 'BrakePressure'], p1: 60, p2: 75 })
  await t.page.evaluate(async () => {
    const { setList } = await import('/src/features/changes/state.ts')
    const { useLayout } = await import('/src/features/workspace/shortcuts.ts')
    const change = (kind, can_id, message, more) => ({ kind, channel: 1, can_id, extended: false, message, ...more })
    setList(useLayout.getState().measurementId, [
      change('set', 432, 'VehicleStatus', { signal: 'VehicleSpeed', value: 0, start_ns: 60e9, end_ns: 62e9 }),
      change('delay', 416, 'VehicleDynamics', { delay_ns: 50e6 }),
      change('remove', 464, 'WheelSpeeds', { start_ns: 90e9, end_ns: 91.5e9 }),
    ])
    useLayout.setState({ changing: 'edit' })
  })
  await t.page.waitForSelector('dialog[open] .changes-list')
}

/** My tokens, with the form for one of the servers. Two Jira are on the same one. */
async function myTokens({ page, size }, host, height) {
  await size(1240, height)
  const server = (service, address, own = null, cloud = false) => ({ service, address, host: address.replace('https://', ''), cloud, allowed: true, can_keep: true, own })
  const own = { ending: '4711', email: '', kept: true, created_at: new Date().toISOString(), used_at: new Date(Date.now() - 7_200_000).toISOString(), until: null, works: true }
  const servers = [server('jira', 'https://example.atlassian.net', null, true), server('jira', 'https://jira.example.com/server01'), server('jira', 'https://jira.example.com/server02'), server('git', 'github.com', own), server('git', 'bitbucket.org')]
  await page.route('**/api/v1/tokens', (route) => route.fulfill({ json: { hours: 12, unused_days: 90, servers } }))
  await page.goto(`${WEB}/#/`)
  await page.locator('.account-button').click()
  await page.getByRole('button', { name: 'Show my tokens' }).click()
  await page.getByRole('button', { name: `Enter the token for ${host}` }).click()
}

/** Opens the list of a field in a new question, and chooses one. `group`: the heading above it */
async function choose(page, field, option, group) {
  await page.locator('.ask-settings').getByRole('button', { name: field }).click()
  const list = page.locator('.choice-list:popover-open')
  await (group ? list.getByRole('group', { name: group }) : list).getByRole('option', { name: option }).first().click()
}
/** Meadas remembers the software that another picture has chosen. */
async function withoutCode(page) {
  await page.locator('.ask-settings').getByText('Source code').waitFor()
  await page.waitForLoadState('networkidle')
  const chosen = page.locator('.ask-code .icon-button')
  while (await chosen.count()) await chosen.first().click()
}

/** A new question about a ticket of tests/fake_jira.py */
async function withTicket(t, height = 840, panel = 360, key = 'BRAKE-147') {
  await t.size(1320, height)
  await t.open('vehicle', { lanes: ['WheelSpeedFL', 'BrakePressure'], view: [62, 72], bottom: 'assistant', list: false })
  await higher(t, panel)
  await t.button('New question').click()
  await withoutCode(t.page)
  await t.page.getByRole('textbox', { name: 'Jira ticket' }).fill(key)
  await t.button('Read the ticket').click()
  await t.button('Content sent to the AI').waitFor()
}

/** Shows the answer of the assistant, which is there since setup.mjs. */
async function analyzed({ page }) {
  await page.waitForSelector('.assistant-list')
  await page.waitForLoadState('networkidle')
  await page.locator('.assistant-list li button').first().click()
  await page.waitForSelector('.answer-report', { timeout: 60_000 })
}

/** The bus log and the file from inside the control unit in one window, with a signal of each in the same lane. */
async function twoFiles(t, options) {
  await t.open('bus', { lanes: ['VehicleSpeed', 'AEB_DecelRequest'], view: [56, 66], p1: 60.5, ...options })
  await t.page.evaluate(async ([open, id]) => {
    const { addBeside, readGroups } = await import('/src/features/workspace/compare.ts')
    const { useWorkspace } = await import('/src/features/workspace/store.ts')
    const s = useWorkspace.getState
    await addBeside(open, [id])
    const inside = (await readGroups(id)).flatMap((group) => group.signals.map((signal) => ({ signal, group, recording: id })))
    for (const [i, name] of [[0, 'VehicleSpeed'], [1, 'Aeb_DecelRequest_f32']]) s().addMany(inside.filter((x) => x.signal.name === name), s().panes[i].id)
    s().select(null)
  }, [t.ids.bus, t.ids.inside])
  await t.settle()
}

/** The knowledge of the drives, or of another workspace. */
async function knowledge({ page, files, button, size }, height, space = 'drives') {
  await size(1240, height)
  await files(space)
  await button(/^Share( Whole team)?$/).click()
  await button('Knowledge').click()
  await page.waitForSelector('.knowledge-dialog[open] li')
}

/** Searches for hard braking in these recordings, or for something else. */
async function searched(t, names, what = condition('LongAccel', '<', -3)) {
  await t.size(1240, 860)
  await t.open('motorway', { lanes: ['LongAccel', 'VehicleSpeed'], bottom: 'events', list: false, panels: events([what], '0.2') })
  await t.button('Search in other recordings').click()
  await t.button('Untick all').click()
  for (const name of names) await t.page.check(`dialog[open] [aria-label="${name}"]`)
  await t.page.locator('dialog[open]').getByRole('button', { name: 'Search', exact: true }).click()
}

/** The start page, as somebody sees it who is not signed in. */
async function signedOut({ page }, width, height) {
  const context = await page.context().browser().newContext({ viewport: { width, height }, deviceScaleFactor: 2, reducedMotion: 'reduce' })
  const other = await context.newPage()
  await other.goto(WEB)
  await other.waitForSelector('.welcome')
  return { page: other }
}
async function cover(t, width, height) {
  const { page } = await signedOut(t, width, height)
  await page.addStyleTag({ content: '.welcome, .login-author, .scene-motion { visibility: hidden }' })
  return { page }
}

/** The page with the DBC and ARXML files of a workspace. A second file is compared. */
async function library({ page, files, size, button }, first, second, space = 'drives') {
  await size(1240, 700)
  await files(space)
  await button('Databases').click()
  await page.waitForSelector('.database-library')
  if (!second) await button(first).click()
  else {
    for (const file of [first, second]) await page.getByRole('checkbox', { name: `Compare ${file}`, exact: true }).check()
    await button('Compare').click()
  }
  await page.waitForSelector('.database-view .row, .database-buses tbody tr')
}

/** A message that is not the same in the two versions of the example, with one of its tabs. */
async function changed(t, tab) {
  await library(t, 'vehicle.dbc', 'vehicle_v2.dbc')
  await t.page.getByRole('row', { name: /VehicleStatus/ }).click()
  if (tab) await t.page.getByRole('tab', { name: tab }).click()
}

/**
 * What two people have reviewed in these files: who has looked at a message, and [message, who, time, text] of the
 * comments. Only for the picture, because the others are taken from the same files at the same time.
 */
async function reviewed({ page }, marks, comments = []) {
  await page.route('**/databases/compare/review?*', async (route) => {
    const url = new URL(route.request().url())
    const files = new URLSearchParams(['before', 'after'].map((x) => [x, url.searchParams.get(x)]))
    const { differences } = await (await page.request.get(`${url.origin}/api/v1/databases/compare?${files}`)).json()
    const key = (name) => {
      const { before, after } = differences.find((d) => (d.after ?? d.before).name === name)
      return `${before?.number ?? ''}-${after?.number ?? ''}`
    }
    await route.fulfill({ json: {
      marks: Object.entries(marks).map(([name, by]) => ({ key: key(name), by, at: '2026-03-12T10:20:00' })),
      comments: comments.map(([name, by, at, text], i) => ({ id: String(i), key: key(name), by, at, text, can_delete: true })),
    } })
  })
}

/** The page of the team of Ann, with more people than there are. */
async function ownTeam(page, more = {}) {
  await page.route(/\/api\/v1\/teams\/[0-9a-f]{32}$/, async (route) => {
    const team = await (await route.fetch()).json()
    await route.fulfill({ json: fullTeam(team, typeof more === 'function' ? more(fullTeam(team)) : more) })
  })
  await page.goto(`${WEB}/#/team`)
  await page.waitForSelector('.team-people tbody tr')
}

/** The prices and bills are invented. Without them, the sample server bills nothing. */
const withPrices = (page) => page.route('**/api/v1/prices', (route) => route.fulfill({ json: prices() }))
async function withBills(page) {
  await page.route('**/api/v1/admin/costs', (route) => route.fulfill({ json: allCosts() }))
  await page.route('**/api/v1/admin/bills?*', (route) => route.fulfill({ json: allBills(new URL(route.request().url()).searchParams.get('month')) }))
  await page.route('**/admin/team-requests', (route) => route.fulfill({ json: [] }))
}

/** Bob, on a PC of his own. The picture is what he sees. */
const asBob = (t, height) => as(t, 'Bob Example', height)
async function as(t, name, height) {
  const context = await t.page.context().browser().newContext({ viewport: { width: 1240, height }, deviceScaleFactor: 2, reducedMotion: 'reduce', locale: 'en-GB', timezoneId: 'UTC', colorScheme: 'light' })
  t.page.once('close', () => void context.close().catch(() => {})) // the browser can be closed already
  const page = await context.newPage()
  await signIn(page, name)
  return page
}

/** Ann starts to work on the open recording together with others, and Bob joins. */
async function together(t, name) {
  await t.page.keyboard.press('Shift+J')
  await t.button('Start').click()
  await t.page.waitForSelector('.live-bar li')
  const bob = await asBob(t, 620)
  await bob.goto(`${WEB}/#/m/${t.ids[name]}/live`)
  await bob.waitForSelector('.live-bar li + li')
  await t.page.waitForSelector('.live-bar li + li')
  return bob
}

async function selectFrames(t) {
  await t.size(1240, 820)
  await t.open('log', { lanes: ['EngineSpeed'], bottom: 'trace', list: false, p1: 41.2 })
  await higher(t, 300)
  await t.settle()
  const rows = t.page.locator('.trace-item .trace-row')
  const at = await rows.evaluateAll((all) => all.findIndex((x) => x.getBoundingClientRect().top > x.closest('.trace-body').getBoundingClientRect().top + 60))
  await rows.nth(at).click({ position: { x: 420, y: 8 } })
  await rows.nth(at + 5).click({ position: { x: 420, y: 8 }, modifiers: ['Shift'] })
  await rows.nth(at + 7).click({ position: { x: 420, y: 8 }, modifiers: ['Control'] })
}

/** As for somebody who has not entered a token yet */
const withoutToken = (page, more = []) => page.route('**/api/v1/ai', async (route) => {
  const response = await route.fetch()
  const state = await response.json()
  const [first, ...others] = state.providers
  const name = 'ai.example.com' // and not the port of the stand-in
  await route.fulfill({ response, json: { ...state, uses: 'own', own: null, shared: { ...state.shared, host: name }, month: null, providers: [{ ...first, name, host: name }, ...others, ...more], day: { used: 230_000, limit: 1_000_000 } } })
})

export const SCENES = {
  // ------------------------------------------------------------------ first steps
  login: (t) => signedOut(t, 1240, 700),
  // The picture of the start page without its words, for the first page of the documents
  cover: (t) => cover(t, 794, 1123),
  'cover-wide': (t) => cover(t, 1280, 720),
  files: async ({ files, size }) => { await size(1240, 600); await files('drives') },
  rename: async ({ files, size, page }) => {
    await size(1240, 600)
    await files('drives')
    await page.getByRole('button', { name: 'Rename city.blf' }).click()
    await page.getByLabel('New name of city.blf').fill('city_wet_road_2')
  },
  guide: async ({ files, size, button, page, dialog }) => {
    await size(1240, 600)
    await files('drives')
    await button('Guide').click()
    await page.waitForSelector('dialog[open] img')
    return dialog()
  },
  manual: async ({ files, size, page }) => {
    await size(1240, 640)
    await files('drives')
    await page.evaluate(() => { location.hash = '#/manual/probes' })
    await page.getByRole('searchbox', { name: 'Search the manual' }).fill('probe')
    // The pictures above load while the page goes there and could move it, so all of them come first.
    await page.evaluate(() => Promise.all([...document.querySelectorAll('.manual img')].map((x) => { x.loading = 'eager'; return x.decode().catch(() => {}) })))
    await page.evaluate(() => document.getElementById('manual-probes').scrollIntoView())
  },

  // ------------------------------------------------------------------ workspaces and files
  upload: async ({ files, size, page, button }) => {
    await size(1240, 560)
    // The uploads stay half done for the picture: only some parts arrive.
    await page.route('**/uploads/*/chunks/*', (route) => (Number(route.request().url().split('/').pop()) < 1 ? route.continue() : undefined))
    await files('winter2')
    const chosen = page.waitForEvent('filechooser')
    await button('Upload').click()
    // The beginning of a real file, so that the server does not refuse it.
    const real = readFileSync(join(WORK, 'samples', 'sample.mf4'))
    await (await chosen).setFiles([90e6, 60e6, 75e6].map((size, i) => {
      const file = join(WORK, `cold_start_0${i + 1}.mf4`)
      writeFileSync(file, Buffer.concat([real, Buffer.alloc(size)]))
      return file
    }))
    await page.locator('.uploads progress, .uploads .bar, .uploads li').first().waitFor()
    await page.waitForTimeout(6000)
  },
  notes: async ({ open, page, ids, size }) => {
    await size(1240, 420)
    // The samples have nothing that cannot be read, so the note is added on its way to the page.
    await page.route(`**/measurements/${ids.mf4}/open`, async (route) => {
      const response = await route.fetch()
      await route.fulfill({ response, json: { ...await response.json(), warnings: ["Group 'Crank angle' is not recorded over time and is not shown."] } })
    })
    await open('mf4', { lanes: ['EngineSpeed'] })
    await page.unroute(`**/measurements/${ids.mf4}/open`)
    return { clip: { x: 0, y: 0, width: 1240, height: 272 } }
  },
  workspaces: async ({ files, size, page }) => {
    await size(1240, 900)
    // As most people see it: Ann is an administrator, who has more in this menu. See "others-workspaces".
    await page.route('**/auth/me', async (route) => {
      const response = await route.fetch(), me = await response.json()
      await route.fulfill({ response, json: { ...me, user: { ...me.user, role: 'member' } } })
    })
    await files('drives')
    await page.click('.space-button')
  },
  examples: async ({ files, size, page }) => {
    await size(1240, 700)
    await files('drives')
    await page.getByRole('button', { name: /^Examples/ }).click()
    await page.getByRole('button', { name: 'My recordings' }).waitFor()
    await page.waitForSelector('a:has-text("vehicle.blf")')
  },
  folder: async ({ files, page, dialog, button }) => {
    await files('drives')
    await button('New folder').click()
    await page.getByLabel('Name', { exact: true }).fill('Snow and ice')
    await page.getByRole('textbox', { name: 'Tags' }).fill('winter, ABS')
    return dialog()
  },
  access: async ({ files, size, page }) => {
    await size(1240, 560)
    // Only in this picture: a real question would be in all others too.
    await page.route('**/access-requests', (route) => route.fulfill({ json: [{ workspace_id: 'x', workspace: 'Engine tests', user_id: 'x', name: 'Carla Example', username: 'carla@example.com', filename: 'sample.mf4', at: '2026-03-12T10:20:00' }] }))
    await files('drives')
    await page.waitForSelector('.access-requests')
    return { clip: { x: 0, y: 0, width: 1240, height: 298 } }
  },
  share: async ({ files, page, dialog, button }) => {
    await files('drives')
    await button(/^Share( Whole team)?$/).click()
    await page.waitForSelector('dialog[open] li')
    await page.route('**/people?*', (route) => route.fulfill({ json: [{ name: 'Carla Weber', username: 'carla@example.com' }] }))
    await page.fill('dialog[open] [aria-label="Name of the person"]', 'carla')
    await page.waitForSelector('dialog[open] .people li')
    return dialog()
  },
  'access-keys': async (t) => {
    await accessKeys(t)
    await t.page.locator('.keys-dialog .access-keys li').nth(1).waitFor()
    return t.around('.keys-dialog', 0)
  },
  'new-access-key': async (t) => {
    await accessKeys(t)
    await t.page.getByLabel('Name of the key').fill('Engine bench 1')
    await t.page.getByRole('button', { name: 'Create key' }).click()
    await t.page.getByRole('button', { name: 'Windows' }).click()
    await t.page.locator('.key-command code').last().evaluate((x) => { x.textContent = x.textContent.replace(location.origin, 'https://meadas.example.com') })
    return t.around('.keys-dialog', 0)
  },
  'filter-files': async ({ files, size, page, around }) => {
    await size(1240, 760)
    await files('drives')
    await page.getByLabel('When').selectOption('30')
    await page.getByRole('combobox', { name: 'Checks' }).selectOption('some')
    await page.getByLabel('Sort by').selectOption('name')
    await page.evaluate(() => localStorage.removeItem('file-sorting')) // else the lists in the next pictures have this order too
    return around(['.appbar', '.file-table'], 0)
  },
  'select-files': async ({ files, size, page }) => {
    await size(1240, 560)
    await files('drives')
    for (const name of ['motorway.blf', 'city.blf', 'country_road.blf']) await page.check(`[aria-label="Select ${name}"]`)
  },
  'deleted-files': async ({ files, page, dialog, button, size }) => {
    await size(1240, 700)
    await files('network')
    await page.click('.space-button')
    await button('Recently deleted').click()
    await page.waitForSelector('dialog[open] li, dialog[open] tr')
    return dialog()
  },
  checks: async ({ files, size, page }) => {
    await size(1240, 480)
    await files('engine')
    await page.click('tr:has-text("sample.blf") .check-result')
  },
  'checks-dialog': async ({ files, page, dialog, button, size }) => {
    await size(1240, 860)
    await files('engine')
    await button('Checks').click()
    await page.waitForSelector('dialog[open] .kinds')
    return dialog()
  },

  // ------------------------------------------------------------------ the graph
  graph: async ({ open, size }) => {
    await size(1300, 800)
    await open('mf4', { lanes: ['EngineSpeed', 'VehicleSpeed', 'EngineState', 'KnockSensor'], p1: 30, p2: 90, select: 'EngineSpeed', bottom: 'statistics' })
  },
  'find-signals': async ({ open, page, size, around }) => {
    await size(1240, 470)
    await open('vehicle', { lanes: ['VehicleSpeed'], list: true })
    await page.fill('.explorer .search input', 'wheel speed')
    await page.waitForTimeout(400)
    return around('.browser', 0)
  },
  toolbar: async ({ open, size, page, around }) => {
    await size(1000, 600)
    await open('mf4', { lanes: ['EngineSpeed', 'VehicleSpeed'], p1: 30, p2: 90, select: 'EngineSpeed', list: false })
    return around('.graph .toolbar, .toolbar', 0)
  },
  grid: async ({ open, size, around, page, inside }) => {
    await size(1240, 520)
    await open('vehicle', { lanes: ['VehicleSpeed', 'BrakePressure', 'LongAccel'], view: [58, 76], p1: 66.9, list: false })
    await inside('features/graph/grid', ({ useGrid }) => useGrid.setState({ grid: 'dots' })) // not saved: other pictures are taken at the same time
    await page.getByRole('button', { name: /^Grid behind/ }).click()
    return around('.graph', 0)
  },
  probes: async ({ open, size, around }) => {
    await size(1240, 640)
    await open('vehicle', { lanes: [['VehicleSpeed'], ['BrakePressure', 'BrakePedalPressure'], ['LongAccel']], view: [58, 76], p1: 64.9, p2: 68.3, list: false, select: 'VehicleSpeed' })
    return around('.graph', 0)
  },
  'play-graph': async ({ open, size, around, inside }) => {
    await size(1240, 560)
    await open('vehicle', { lanes: ['VehicleSpeed', 'BrakePressure', 'LongAccel'], view: [58, 76], p1: 66.9, list: false })
    await inside('features/analysis/play', ({ usePlay }) => usePlay.setState({ playing: true })) // P1 stands still for the picture
    return around('.graph', 0)
  },
  'video-panel': async (t) => {
    await t.size(1240, 900)
    await t.open('vehicle', { lanes: ['VehicleSpeed', 'BrakePressure'], view: [50, 80], p1: 66.4, bottom: 'video', list: false })
    await higher(t, 330)
    await t.page.waitForFunction(() => { const v = document.querySelector('.watch video'); return v?.readyState >= 2 && !v.seeking && Math.abs(v.currentTime - 66.4) < 0.01 })
  },
  samples: async ({ open, size, around, page }) => {
    await size(1240, 460)
    await open('mf4', { lanes: [['VehicleSpeed'], ['LongAccel']], view: [23.9, 24.15], p1: 24.02, list: false, select: ['VehicleSpeed', 'LongAccel'] })
    return around('.graph', 0)
  },
  'go-to-data': async ({ open, page, size, around }) => {
    await size(1240, 460)
    // All signals of the samples have data from start to end, so one is made shorter on its way to the page.
    const [from, to] = [117e9, 119e9]
    await page.route('**/signals/query', async (route) => {
      const response = await route.fetch()
      const answer = await response.json()
      for (const s of answer.signals) {
        if (s.discrete || !s.t_ns?.length || Math.max(...s.values) > 20) continue
        const kept = s.t_ns.flatMap((t, i) => (t >= from && t <= to ? [i] : []))
        for (const key of ['t_ns', 'values', 'index']) s[key] = kept.map((i) => s[key][i])
        Object.assign(s, { first_ns: from, last_ns: to })
      }
      await route.fulfill({ response, json: answer })
    })
    await open('mf4', { lanes: ['EngineSpeed', 'KnockSensor'], list: false })
    await page.waitForSelector('.lane-state button')
    return around('.graph', 0)
  },
  stacked: async ({ open, size, around }) => {
    await size(1240, 560)
    await open('vehicle', { lanes: [['WheelSpeedFL', 'WheelSpeedFR', 'WheelSpeedRL', 'WheelSpeedRR', 'YawRate']], list: false, stacked: true, p1: 42 })
    return around('.graph', 0)
  },
  'number-format': async ({ open, page, size, settle, around, inside }) => {
    await size(1240, 560)
    await open('log', { lanes: ['AliveCounter', 'BatteryCounter'], list: false, view: [40, 44], p1: 41.2, p2: 42.7 })
    await inside('features/workspace/store', ({ useWorkspace }) => useWorkspace.setState((s) => ({ // not saved: other pictures are taken at the same time
      signals: Object.fromEntries(Object.entries(s.signals).map(([id, x]) => [id, { ...x, style: { ...x.style, format: x.name === 'AliveCounter' ? 'bin' : 'hex' } }])),
    })))
    await settle()
    await page.locator('.base-button').click()
    await page.waitForSelector('.base-menu')
    return around(['.graph'], 0)
  },
  'signal-properties': async ({ open, page, size, around }) => {
    await size(1240, 560)
    await open('mf4', { lanes: ['EngineSpeed', 'VehicleSpeed', 'CoolantTemp'], list: false })
    await page.locator('.legend-row, .legend [role=row], .legend li').filter({ hasText: 'EngineSpeed' }).first().dblclick()
    await page.waitForSelector('.style-panel')
    return around(['.graph'], 0)
  },
  'many-signals': async ({ open, page, size, around }) => {
    await size(1240, 540)
    const names = Array.from({ length: 32 }, (_, i) => `Obj${String(i + 1).padStart(2, '0')}_DistX`)
    await open('vehicle', { lanes: [names], list: false, view: [0, 60], p1: 20 })
    await page.mouse.move(760, 330)
    return around('.graph', 0)
  },

  // ------------------------------------------------------------------ values
  statistics: async ({ open, size, around }) => {
    await size(1240, 780)
    await open('mf4', { lanes: ['EngineSpeed', 'VehicleSpeed', 'EngineState', 'KnockSensor'], p1: 30, p2: 90, select: 'EngineSpeed', bottom: 'statistics', list: false })
    return around('.bottom', 0)
  },
  table: async ({ open, size }) => {
    await size(1240, 780)
    await open('mf4', { lanes: ['EngineSpeed', 'VehicleSpeed', 'EngineState'], view: [20, 60], p1: 41.98, select: 'EngineSpeed', bottom: 'table', list: false, panels: { table: { rowsOf: 'EngineSpeed', changes: false, follow: true } } })
  },
  histogram: async ({ open, size }) => {
    await size(1240, 780)
    await open('log', { lanes: ['Gear', 'EngineSpeed'], p1: 47, select: 'EngineSpeed', bottom: 'histogram', list: false, panels: { histogram: { signal: 'EngineSpeed', range: 'view', measure: 'time' } } })
  },
  spectrum: async ({ open, size }) => {
    await size(1240, 780)
    await open('mf4', { lanes: ['EngineSpeed'], select: 'EngineSpeed', view: [27, 41], bottom: 'spectrum', list: false, panels: { spectrum: { signal: 'EngineSpeed', range: 'view', smooth: false, log: true } } })
  },
  'xy-plot': async ({ open, size }) => {
    await size(1240, 820)
    await open('mf4', { lanes: ['EngineSpeed', 'VehicleSpeed'], p1: 14, bottom: 'xy', list: false, panels: { xy: { x: 'VehicleSpeed', y: 'EngineSpeed', range: 'view' } } })
  },
  'xy-time': async (t) => {
    await t.size(1240, 820)
    await t.open('vehicle', { lanes: ['VehicleSpeed', 'BrakePressure'], view: [57, 69], p1: 66, bottom: 'xy', list: false, panels: { xy: { x: 'VehicleSpeed', y: 'BrakePressure', range: 'view', timed: true } } })
    await higher(t, 380)
    return t.around('.bottom', 0)
  },

  // ------------------------------------------------------------------ computed signals
  'quick-formulas': async (t) => {
    await t.size(1240, 900)
    await t.open('log', { lanes: ['VehicleSpeed'], select: 'VehicleSpeed', list: false })
    await layout(t, { computing: { signal: null } })
    await t.button('Outside limits').click()
    const fields = t.page.locator('.quick-fields input[inputmode=decimal]')
    await fields.nth(0).fill('0')
    await fields.nth(1).fill('95')
    return t.dialog()
  },
  'computed-signal': async ({ open, size, page }) => {
    await size(1240, 700)
    await open('mf4', { lanes: ['EngineSpeed', 'EngineTorque', 'EnginePower'], p1: 41, p2: 53, list: true, select: 'EnginePower' })
  },

  // ------------------------------------------------------------------ events
  events: async ({ open, size }) => {
    await size(1240, 800)
    await open('city', { lanes: ['VehicleSpeed', 'LongAccel', 'BrakePressed'], bottom: 'events', list: false, panels: events([condition('LongAccel', '<', -2), condition('VehicleSpeed', '>', 10)], '0.2') })
  },
  'events-many': async ({ open, size }) => {
    await size(1240, 780)
    await open('country_road', { lanes: ['VehicleSpeed'], bottom: 'events', list: false, panels: events([pattern('*_Status', '=', 'Fault')]) })
  },
  search: async (t) => {
    await searched(t, ['city.blf', 'country_road.blf', 'motorway.blf', 'parking.blf', 'roadworks.blf', 'vehicle.blf'])
    await t.page.waitForSelector('.search-results .hits')
    return t.dialog()
  },
  'search-names': async (t) => {
    await searched(t, ['motorway.blf', 'other_car.blf'], condition('VehicleSpeed', '>', 125))
    await t.button('Ask the AI').last().click()
    await t.page.waitForSelector('.question :text("The AI suggests")')
    return t.dialog()
  },

  // ------------------------------------------------------------------ several files
  'file-tabs': async ({ files, size, page, button, settle, inside, open }) => {
    await size(1240, 640)
    await files('drives')
    for (const name of ['motorway.blf', 'city.blf', 'country_road.blf']) await page.check(`[aria-label="Select ${name}"]`)
    await button('Open with same signals').click()
    await page.waitForSelector('.file-tabs')
    await settle()
    await open('city', { lanes: ['VehicleSpeed', 'LongAccel', 'BrakePressure'], view: [50, 75], p1: 60.9 })
  },
  // Only the names in the window are changed, so that the other pictures do not need more recordings.
  'file-list': async ({ size, page, open, inside, ids, settle, around }) => {
    await size(1240, 640)
    await open('city', { lanes: ['VehicleSpeed', 'LongAccel', 'BrakePressure'], view: [50, 75], p1: 60.9 })
    await inside('features/workspace/openFiles', ({ useOpenFiles }, id) => useOpenFiles.setState((s) => ({
      ...s, linked: true,
      files: Array.from({ length: 10 }, (_, i) => ({ id: i === 2 ? id : String(i).repeat(32), filename: `2026-03-12_ProjectX_BrakeTest_Run_${String(i + 1).padStart(2, '0')}.blf`, format: 'blf' })),
    })), ids.city)
    await inside('api/queryClient', ({ queryClient }, id) => queryClient.setQueryData(['measurement', id], (m) => ({ ...m, filename: '2026-03-12_ProjectX_BrakeTest_Run_03.blf' })), ids.city)
    await settle()
    await page.locator('.file-tabs .count').click()
    await page.waitForSelector('.open-list [role=option]')
    const { clip } = await around(['.file-tabs', '.open-list'], 0)
    return { clip: { ...clip, height: clip.height + 14 } }
  },
  comparison: async ({ open, size, page, ids, settle }) => {
    await size(1240, 720)
    await open('motorway', { lanes: ['VehicleSpeed', 'LongAccel'], p1: 58, list: true })
    await page.evaluate(async (id) => {
      const { api } = await import('/src/api/client.ts')
      const { useWorkspace } = await import('/src/features/workspace/store.ts')
      const s = useWorkspace.getState()
      const groups = await api.channels(id)
      s.compare({ id, filename: 'roadworks.blf', start_time_ns: null, canLog: true, duration: 119.9e9 })
      for (const [i, name] of ['VehicleSpeed', 'LongAccel'].entries()) for (const group of groups) for (const signal of group.signals) if (signal.name === name) useWorkspace.getState().add(signal, group, useWorkspace.getState().panes[i].id, id)
      useWorkspace.getState().select(null)
    }, ids.roadworks)
    await settle()
  },
  'two-files-list': async (t) => {
    await t.size(1240, 440)
    await t.files('e'.repeat(32))
    await t.page.getByLabel('Search files').fill('city')
    for (const name of ['city.blf', 'city.mf4']) await t.page.check(`[aria-label="Select ${name}"]`)
  },
  'two-files': async (t) => {
    await t.size(1240, 720)
    await t.files('e'.repeat(32))
    await t.button('Open with city.mf4').click()
    await t.page.locator('.recordings [role=radio]', { hasText: 'city.mf4' }).waitFor()
    await twoFiles(t)
    await layout(t, { listed: t.ids.inside })
  },
  'two-files-answer': async (t) => {
    await t.size(1440, 1000)
    await twoFiles(t, { bottom: 'assistant', list: false })
    await higher(t, 400)
    await analyzed(t)
  },
  'move-recording': async (t) => {
    await t.size(1240, 720)
    await twoFiles(t)
    await layout(t, { listed: t.ids.inside })
    await t.button('Same start').click()
    await t.button('Automatic').click()
    await t.page.locator('.position [role=status]', { hasText: 'here to' }).waitFor()
    await t.settle()
  },
  'compare-window': async (t) => {
    await t.size(1240, 720)
    await t.open('motorway', { lanes: ['VehicleSpeed', 'LongAccel'] })
    await t.button('Compare').click()
    await t.page.waitForSelector('dialog[open] .compare-list li')
    return t.dialog()
  },

  // ------------------------------------------------------------------ keep and share
  displays: async (t) => {
    await t.size(1240, 560)
    await t.open('vehicle', { lanes: ['VehicleSpeed', 'BrakePressure', 'LongAccel'], list: false, p1: 66 })
    await layout(t, { displays: true })
    await t.page.waitForSelector('.popup')
  },
  bookmark: async (t) => {
    await t.size(1240, 660)
    await t.open('vehicle', { lanes: ['VehicleSpeed', 'BrakePressure'], view: [55, 80], bottom: 'bookmarks', list: false, p1: 67.1 })
  },
  // What Bob sees while Ann shows something. No other scene opens this recording: its button Collaborate would have a number.
  live: async (t) => {
    await t.open('parking', { lanes: ['VehicleSpeed', 'SteeringWheelAngle'], view: [20, 60], list: false, p1: 30, p2: 45 })
    const bob = await together(t, 'parking')
    const plot = await t.page.locator('.u-over').first().boundingBox()
    await t.page.mouse.move(plot.x + plot.width * 0.52, plot.y + 90)
    await bob.waitForSelector('.lane-pointers b')
    return { page: bob }
  },
  // The same from the other side: what Ann sees when Bob asks. In a recording that is in no other session.
  'live-control': async (t) => {
    await t.size(1240, 560)
    await t.open('other', { lanes: ['v_Fzg_angez', 'LRW_Winkel'], view: [20, 60], list: false })
    await t.page.keyboard.press('Shift+J')
    await t.button('Start').click()
    await t.page.waitForSelector('.live-bar li')
    // Bob cannot open this one, so the server says for the picture that he is there.
    await t.page.route('**/live/sync', async (route) => {
      const response = await route.fetch()
      const answer = await response.json()
      await route.fulfill({ response, json: { ...answer, people: [...answer.people, { client: 'bob', name: 'Bob Example', following: true, pointer: null, mark: null, asks: true, may_take: false }] } })
    })
    await t.page.waitForSelector('.live-question')
    return { clip: { x: 0, y: 0, width: 1240, height: 330 } }
  },
  export: async (t) => {
    await t.size(1240, 900)
    await t.open('vehicle', { lanes: ['VehicleSpeed', 'BrakePressure', 'LongAccel'], p1: 60, p2: 75 })
    await layout(t, { exporting: true })
    return t.dialog()
  },
  changes: async (t) => {
    await t.size(1240, 900)
    await changing(t)
    return t.dialog()
  },
  'change-form': async (t) => {
    await t.size(1240, 900)
    await changing(t)
    const { page } = t
    await page.getByRole('button', { name: 'Edit VehicleSpeed = 0' }).click()
    await page.waitForSelector('.change-form [aria-label=Value]')
    return t.dialog()
  },
  video: async (t) => {
    await t.size(1240, 900)
    await t.open('vehicle', { lanes: ['VehicleSpeed', 'BrakePressure'], p1: 60, p2: 75, bottom: 'vehicle' })
    await layout(t, { filming: true })
    return t.dialog()
  },

  // ------------------------------------------------------------------ bus logs
  databases: async (t) => {
    await t.size(1240, 640)
    await t.open('nameless', { bottom: 'trace', list: true })
    await t.page.waitForSelector('.suggested-databases')
  },
  'database-better': async (t) => {
    await t.size(1240, 640)
    await t.open('other', { lanes: ['v_Fzg_angez', 'LRW_Winkel'], view: [20, 60], better: true })
    await t.page.waitForSelector('.better-database')
  },
  database: async (t) => {
    await library(t, 'vehicle.dbc')
    await t.page.getByRole('row', { name: /VehicleStatus/ }).click()
  },
  'database-compare': async (t) => {
    await reviewed(t, { SteeringSensor: 'Ann Example' })
    await changed(t)
    await t.page.waitForSelector('.signs svg')
  },
  'database-review': async (t) => {
    await reviewed(t, { SteeringSensor: 'Ann Example', VehicleStatus: 'Bob Example', VehicleDynamics: 'Bob Example' }, [
      ['VehicleStatus', 'Bob Example', '2026-03-12T10:20:00', 'The supplier has confirmed the new factor of BrakePressure.'],
      ['VehicleStatus', 'Ann Example', '2026-03-12T11:05:00', 'Thanks. I change our displays.'],
      ['TirePressure', 'Bob Example', '2026-03-12T11:30:00', 'Do we need this message?'],
    ])
    await changed(t)
    await t.page.waitForSelector('.review-comments li')
  },
  // What Bob sees while Ann goes through the differences
  'database-together': async (t) => {
    await library(t, 'vehicle.dbc', 'vehicle_v2.dbc', 'supplier')
    await t.button('Collaborate').click()
    await t.button('Start').click()
    await t.page.waitForSelector('.live-bar li')
    const bob = await asBob(t, 720)
    await bob.goto(t.page.url())
    await bob.waitForSelector('.live-bar li + li')
    await t.page.getByRole('row', { name: /VehicleStatus/ }).click()
    await bob.waitForSelector('.database-list .row.active:has-text("VehicleStatus") .avatar')
    return { page: bob }
  },
  'database-library': async (t) => {
    await t.size(1240, 470)
    await t.page.route('**/comparisons?*', async (route) => {
      const files = await (await t.page.request.get(route.request().url().replace('/comparisons', '/databases'))).json()
      const id = (name) => files.find((f) => f.filename === name).id
      await route.fulfill({ json: [{ id: 'x', before: id('vehicle.dbc'), after: id('vehicle_v2.dbc'), before_cluster: '', after_cluster: '', joined: '', apart: '', before_name: 'vehicle.dbc', after_name: 'vehicle_v2.dbc', reviewed: 4, comments: 3, updated_by: 'Bob Example', updated_at: '2026-03-12T11:30:00', live: ['Bob Example'], can_delete: true }] })
    })
    await t.files('drives')
    await t.button('Databases').click()
    for (const file of ['vehicle.dbc', 'vehicle_v2.dbc']) await t.page.getByRole('checkbox', { name: `Compare ${file}`, exact: true }).check()
  },
  'database-node': async (t) => {
    await library(t, 'vehicle.dbc', 'vehicle_v2.dbc')
    await t.page.getByRole('combobox', { name: 'Node' }).selectOption('GNSS')
    await t.button('Receives').click()
    await t.page.getByRole('row', { name: /VehicleStatus/ }).click()
  },
  'database-similar': async (t) => {
    await library(t, 'vehicle.dbc', 'vehicle_v2.dbc')
    await t.page.getByRole('row', { name: /Lane_NextRight/ }).click()
    await t.page.getByRole('tab', { name: /Similar messages/ }).click()
    await t.page.waitForSelector('.similar tbody tr')
  },
  'database-bits': (t) => changed(t, 'Bit layout'),
  'database-values': async (t) => {
    await changed(t, 'Values')
    const select = t.page.getByRole('combobox', { name: 'Recording' })
    await select.locator('option', { hasText: 'vehicle.blf' }).waitFor({ state: 'attached' })
    await select.selectOption({ label: 'vehicle.blf' })
    await t.page.waitForSelector('.curve')
    await t.page.hover('.curve svg')
  },
  'database-usage': async (t) => {
    await library(t, 'vehicle.dbc', 'vehicle_v2.dbc')
    await t.button(/Used in this workspace/).click()
    await t.page.waitForSelector('dialog[open] tbody tr')
    return t.dialog()
  },
  'database-fit': async (t) => {
    await library(t, 'vehicle.dbc', 'vehicle_v2.dbc')
    await t.button('Check with a recording').click()
    const select = t.page.getByRole('combobox', { name: 'Recording' })
    await select.locator('option', { hasText: 'vehicle.blf' }).waitFor({ state: 'attached' })
    await select.selectOption({ label: 'vehicle.blf' })
    await t.page.waitForSelector('dialog[open] tbody tr')
    return t.dialog()
  },
  'database-buses': async (t) => {
    await library(t, 'sample_network.arxml', 'sample_network_v2.arxml', 'network')
    await t.size(1240, 380)
    await t.page.waitForSelector('.database-buses tbody tr')
  },
  trace: async (t) => {
    await t.size(1240, 820)
    await t.open('log', { lanes: ['EngineSpeed', 'VehicleSpeed'], bottom: 'trace', list: false, p1: 41.2, view: [30, 60] })
    await higher(t, 330)
    await t.settle()
    await t.page.locator('.trace-row:has-text("VehicleMotion") button[aria-label="Show details"]').nth(0).click()
  },
  'mf4-frames': async (t) => {
    await t.size(1240, 780)
    await t.open('logger', { lanes: ['EngineSpeed', 'KnockSensor'], bottom: 'trace', list: true, p1: 11.2, view: [0, 40] })
  },
  'trace-window': async (t) => {
    // Two windows cannot be in one picture, so both are taken and put next to each other.
    await t.size(1060, 860)
    await t.open('diagnostics', { bottom: 'diagnostics', list: false, lanes: [] })
    await higher(t, 200)
    await t.page.getByRole('button', { name: /^DTCs/ }).click()
    await t.page.getByRole('row', { name: /P0301-00/ }).click()
    const [win] = await Promise.all([t.page.context().waitForEvent('page'), t.page.locator('.dtc-history').getByRole('button', { name: /own window/ }).first().click()])
    await win.setViewportSize({ width: 800, height: 520 })
    await win.waitForSelector('.trace-row.selected')
    await t.settleIn(win)
    const taken = [await t.page.locator('.bottom').screenshot(), await win.screenshot()].map((png) => `data:image/png;base64,${png.toString('base64')}`)
    await win.close()
    const page = await t.page.context().newPage()
    await page.setViewportSize({ width: 1240, height: 780 })
    await page.setContent(`<style>body{margin:0;background:#dfe5ea}div{position:relative;width:1240px;height:640px}img{position:absolute;border:1px solid #8a97a3;border-radius:6px;box-shadow:0 6px 24px rgb(0 0 0/28%)}</style><div><img src="${taken[0]}" style="left:16px;top:16px;width:900px"><img src="${taken[1]}" style="right:16px;bottom:16px;width:720px"></div>`)
    return { page, ...(await t.aroundIn(page, 'div', 0)) }
  },
  'trace-fixed': async (t) => {
    await t.size(1240, 700)
    await t.open('log', { lanes: ['EngineSpeed'], bottom: 'trace', list: false, p1: 41.2, panels: { trace: { fixed: true, filter: { channel: null, direction: null, errorsOnly: false, search: '', messages: null, data: '', changed: '' }, typed: '', onlyFound: false, sorting: { all: null, fixed: null }, follow: true, pins: [] } } })
    await higher(t, 300)
    return t.around('.trace', 0)
  },
  'trace-menu': async (t) => {
    await t.size(1240, 820)
    await t.open('log', { lanes: ['EngineSpeed'], bottom: 'trace', list: false, p1: 41.2 })
    await higher(t, 300)
    await t.settle()
    await t.page.locator('.trace-row:has-text("SteeringAngle")').nth(1).click({ button: 'right', position: { x: 420, y: 8 } })
    await t.page.waitForSelector('.row-menu')
    return t.around(['.trace', '.row-menu'], 0)
  },
  'trace-select': async (t) => {
    await selectFrames(t)
    return t.around('.trace', 0)
  },
  'trace-export': async (t) => {
    await selectFrames(t)
    await t.button('Export frames').click()
    await t.page.waitForSelector('dialog[open]')
    return t.dialog()
  },
  'trace-filter': async (t) => {
    await t.size(1240, 820)
    await t.open('log', { lanes: ['EngineSpeed'], bottom: 'trace', list: false, p1: 41.2 })
    await higher(t, 300)
    await t.button('Filter').click()
    await t.page.getByText('Changed only').click()
    await t.settle()
    return t.around('.trace', 0)
  },
  messages: async (t) => {
    await t.size(1240, 760)
    await t.open('log', { lanes: ['EngineSpeed'], bottom: 'trace', list: false })
    await t.page.locator('.messages-button button').first().click()
    await t.page.waitForSelector('dialog[open]')
    return t.dialog()
  },
  buses: async (t) => {
    await t.size(1240, 760)
    await t.open('network', { bottom: 'trace', list: true, lanes: [] })
    await higher(t, 300)
  },
  containers: async (t) => {
    await t.size(1240, 700)
    await t.open('container', { bottom: 'trace', list: true, lanes: [], p1: 5, panels: { trace: { fixed: true, filter: { channel: null, direction: null, errorsOnly: false, search: '', messages: null, data: '', changed: '' }, typed: '', onlyFound: false, sorting: { all: null, fixed: null }, follow: true, pins: [] } } })
    await higher(t, 300)
  },

  // ------------------------------------------------------------------ bus health
  'bus-health': async (t) => {
    await t.size(1240, 820)
    await t.open('log', { lanes: ['VehicleSpeed'], bottom: 'bus', list: false, panels: { bus: { view: 'findings', search: '', kind: null, channel: null, rates: {} } } })
    await higher(t, 300)
    return t.around('.bottom', 0)
  },
  'bus-counters': async (t) => {
    await t.size(1240, 760)
    await t.open('log', { lanes: ['VehicleSpeed'], bottom: 'bus', list: false, panels: { bus: { view: 'checks', search: '', kind: null, channel: null, rates: {} } } })
    await higher(t, 420)
    return t.around('.bottom', 0)
  },
  'bus-messages': async (t) => {
    await t.size(1240, 780)
    await t.open('log', { lanes: ['VehicleSpeed'], bottom: 'bus', list: false, panels: { bus: { view: 'messages', search: '', kind: null, channel: null, rates: {} } } })
    await higher(t, 380)
    return t.around('.bottom', 0)
  },
  columns: async (t) => {
    await t.size(1240, 820)
    await t.open('log', { lanes: ['VehicleSpeed'], bottom: 'bus', list: false, panels: { bus: { view: 'messages', search: '', kind: null, channel: null, rates: {} } } })
    await higher(t, 200)
    await t.page.locator('.bus').getByRole('button', { name: 'Columns', exact: true }).click()
    await t.page.waitForSelector('.columns-menu')
    return t.around('.bottom', 0)
  },
  'bus-load': async (t) => {
    await t.size(1240, 780)
    await t.open('log', { lanes: ['VehicleSpeed'], bottom: 'bus', list: false, panels: { bus: { view: 'load', search: '', kind: null, channel: null, rates: {} } } })
    await higher(t, 300)
    return t.around('.bottom', 0)
  },
  checksum: async (t) => {
    await t.size(1240, 860)
    await t.open('log', { lanes: ['VehicleSpeed'], bottom: 'bus', list: false, panels: { bus: { view: 'checks', search: '', kind: null, channel: null, rates: {} } } })
    await t.button('Algorithm of BatteryCRC').click()
    await t.page.waitForSelector('dialog[open]')
    return t.dialog()
  },
  'checksum-many': async (t) => {
    await t.size(1240, 1000)
    await t.open('checksums', { lanes: [], bottom: 'bus', list: false, panels: { bus: { view: 'checks', search: '', kind: null, channel: null, rates: {} } } })
    await t.button('Apply an algorithm').click()
    const dialog = t.page.locator('dialog[open]')
    await dialog.getByLabel('Algorithm', { exact: true }).selectOption({ label: 'New algorithm …' })
    await dialog.getByLabel('Name').fill('Supplier B, sum of half bytes')
    await dialog.getByLabel('How it is calculated').fill('sum(nibbles(data), DataID) ^ 0x5A')
    // As in checksums.py
    await dialog.getByLabel('DataID', { exact: true }).fill('DoorStatus 0x21\nMirrorStatus 0x35\nSeatStatus 0x48\nWiperStatus 0x5C\nLampStatus 0x63\nWindowStatus 0x7A\nHornStatus 0x86')
    await dialog.getByLabel('DataID', { exact: true }).evaluate((x) => { x.scrollTop = 0 })
    await dialog.getByRole('button', { name: 'Select those that fit (7)' }).click()
    await t.page.mouse.move(0, 0)
    return t.dialog()
  },

  // ------------------------------------------------------------------ diagnostics
  diagnostics: async (t) => {
    await t.size(1240, 820)
    await t.open('diagnostics', { bottom: 'diagnostics', list: false, lanes: [] })
    await higher(t, 200)
    await t.page.getByRole('row', { name: /11 DTCs/ }).click()
    // The bytes of the DTC below the mouse are marked.
    await t.page.hover('.diagnostic-fields summary:has-text("P0301-00")')
    return t.around('.bottom', 0)
  },
  dtcs: async (t) => {
    await t.size(1240, 820)
    await t.open('diagnostics', { bottom: 'diagnostics', list: false, lanes: [] })
    await higher(t, 200)
    await t.page.getByRole('button', { name: /^DTCs/ }).click()
    await t.page.getByRole('row', { name: /P0301-00/ }).click()
    return t.around('.bottom', 0)
  },
  'diagnostics-ethernet': async (t) => {
    await t.size(1240, 820)
    await t.open('ethernet', { bottom: 'diagnostics', list: false, lanes: [] })
    await higher(t, 200)
    // The rows below the visible ones are drawn when somebody scrolls to them.
    await t.page.locator('.row-list').evaluate((list) => [list, ...list.querySelectorAll('*')].forEach((x) => (x.scrollTop = 1e6)))
    await t.page.getByRole('row', { name: /Not delivered/ }).click()
    await t.page.waitForSelector('.diagnostic-message')
    return t.around('.bottom', 0)
  },
  'diagnostics-names': async (t) => {
    await t.size(1240, 820)
    await t.open('diagnostics', { bottom: 'diagnostics', list: false, lanes: [] })
    await t.page.getByRole('button', { name: /^Names/ }).click()
    await t.page.waitForSelector('dialog[open] .names-files .small:has-text("DTCs")')
    return t.dialog()
  },
  'diagnostics-layout': async (t) => {
    await t.size(1240, 960)
    await t.open('layout', { bottom: 'diagnostics', list: false, lanes: [] })
    await higher(t, 200)
    await t.page.locator('.row-list [role="row"]', { hasText: 'Engine speed = ' }).nth(3).click()
    // The bytes of the value below the mouse are marked.
    await t.page.locator('.diagnostic-fields').getByText('Gear', { exact: true }).hover()
    await t.page.locator('.diagnostic-fields').getByText('Torque', { exact: true }).scrollIntoViewIfNeeded()
    return t.around('.bottom', 0)
  },
  'diagnostics-variant': async (t) => {
    await t.size(1240, 820)
    await t.open('described', { bottom: 'diagnostics', list: false, lanes: [] })
    await t.page.getByRole('button', { name: /^Names/ }).click()
    await t.page.waitForSelector('dialog[open] .names-layers select')
    return t.dialog()
  },
  'diagnostics-curves': async (t) => {
    await t.size(1240, 860)
    await t.open('diagnostics', { bottom: 'diagnostics', lanes: ['Engine speed'], p1: 23, view: [19, 27] })
    await t.button('Do not suggest this for this recording').click()
    await higher(t, 450)
    await t.page.fill('[aria-label="Filter by DTC, identifier or service"]', '0xF40D 0x22')
    await t.page.locator('.row-list [role="row"]', { hasText: 'Vehicle speed = ' }).nth(6).click()
    await t.page.waitForSelector('.diagnostic-curves')
    await t.inside('features/workspace/store', ({ useWorkspace }, view) => useWorkspace.getState().setView(view), { start: 19e9, end: 27e9 })
    await t.settle()
  },
  'diagnostics-identifiers': async (t) => {
    await t.size(1240, 820)
    await t.open('diagnostics', { bottom: 'diagnostics', list: false, lanes: [] })
    await t.button('Identifiers').click()
    await t.page.waitForSelector('dialog[open] input')
    return t.dialog()
  },
  'diagnostics-own': async (t) => {
    await t.size(1240, 820)
    await t.open('diagnostics', { bottom: 'diagnostics', list: false, lanes: [] })
    await t.inside('features/analysis/diagnostics', ({ useDiagnostics }, links) => useDiagnostics.setState({ links }), '1-7E0.1-7E8')
    await t.page.waitForSelector('.own-identifiers')
    await t.settle()
    return t.around('.bottom', 0)
  },

  // ------------------------------------------------------------------ vehicle
  'vehicle-path': (t) => vehicle(t, 'vehicle', 40, { view: 'path', whole: true }),
  'vehicle-around': (t) => vehicle(t, 'vehicle', 64, { view: 'around' }),
  'vehicle-object': async (t) => {
    await vehicle(t, 'vehicle', 64, { view: 'around' })
    await t.page.waitForSelector('.road-users li li')
    const scene = await t.page.locator('.vehicle-scene').boundingBox()
    const find = async () => { // the car on the right, which two sensors see
      for (let x = scene.x + scene.width * 0.3; x < scene.x + scene.width - 20; x += 12) for (let y = scene.y + 20; y < scene.y + scene.height - 20; y += 12) {
        await t.page.mouse.move(x, y)
        if ((await t.page.locator('.object-tip section').count()) > 1) return
      }
      throw new Error('No object that two sensors see')
    }
    await find()
    await t.page.mouse.down()
    await t.page.mouse.up()
    await t.page.waitForSelector('.road-users .sources')
    return t.around('.vehicle', 0)
  },
  'vehicle-3d': (t) => vehicle(t, 'motorway', 37, { view: '3d' }),
  'vehicle-parts': async (t) => {
    await vehicle(t, 'vehicle', 66.4, { view: 'parts', lanes: ['WheelSpeedFL'] })
    await t.page.waitForSelector('.car-picture canvas')
    await t.page.locator('.car-parts button', { hasText: 'WheelSpeedFL' }).click() // not by its role: the browser leaves out what is not in sight
    await t.page.waitForTimeout(1500) // the camera flies there
    return t.around('.vehicle', 0)
  },
  'vehicle-parts-apart': async (t) => {
    await vehicle(t, 'vehicle', 40, { view: 'parts' })
    await t.page.waitForSelector('.car-picture canvas')
    await t.inside('features/analysis/vehicle', ({ useVehicle }) => useVehicle.setState({ part: { kind: 'part', id: 'engine' }, apart: 0.7, through: false }))
    await t.page.waitForTimeout(1500)
    return t.around('.vehicle', 0)
  },
  'vehicle-functions': (t) => vehicle(t, 'city', 60.4, { view: 'around' }),
  'vehicle-dashboard': (t) => vehicle(t, 'motorway', 34, { view: '3d', dashboard: true }),
  'vehicle-dashboard-large': (t) => vehicle(t, 'city', 60.4, { view: '3d', dashboard: true, large: true, height: 1050 }),
  'vehicle-doors': (t) => vehicle(t, 'vehicle', 96, { view: '3d', dashboard: true }),
  'side-by-side': async (t) => {
    await vehicle(t, 'vehicle', 66.4, { view: '3d', before: async () => {
      await t.button('Side by side').click()
      await t.page.waitForFunction(() => { const v = document.querySelector('.watch video'); return v?.readyState >= 2 && !v.seeking && Math.abs(v.currentTime - 66.4) < 0.01 })
      await t.page.waitForSelector('.vehicle-main canvas')
    } })
    return t.around('.bottom', 0)
  },
  'vehicle-signals': async (t) => {
    await vehicle(t, 'vehicle', 64, { view: 'around', height: 960 })
    await t.inside('features/analysis/vehicle', ({ useVehicle }) => useVehicle.setState({ editing: true }))
    return t.around('.vehicle', 0)
  },
  'vehicle-signals-help': async (t) => {
    await vehicle(t, 'vehicle', 64, { view: 'around', height: 960 })
    await t.inside('features/analysis/vehicle', ({ useVehicle }) => useVehicle.setState({ editing: true }))
    await t.button('Large window').click()
    const row = t.page.locator('.vehicle-role', { has: t.page.getByRole('button', { name: 'Steering wheel', exact: true }) })
    await row.getByRole('button', { name: 'Steering wheel', exact: true }).click()
    await t.page.waitForSelector('.input-guide')
    return t.dialog()
  },
  'vehicle-signals-large': async (t) => {
    await vehicle(t, 'vehicle', 64, { view: 'around', height: 860 })
    await t.inside('features/analysis/vehicle', ({ useVehicle }) => useVehicle.setState({ editing: true }))
    await t.button('Large window').click()
    return t.dialog()
  },
  'vehicle-signals-find': async (t) => {
    await vehicle(t, 'vehicle', 64, { view: 'around', height: 860 })
    await t.inside('features/analysis/vehicle', ({ useVehicle }) => useVehicle.setState({ editing: true }))
    await t.page.getByLabel('Find an input or a signal').fill('steering')
    await t.page.waitForSelector('.vehicle-setup.finding')
    return t.around('.vehicle aside', 0)
  },
  'vehicle-unit': async (t) => {
    await vehicle(t, 'vehicle', 64, { view: 'around', height: 960 })
    await t.inside('features/analysis/vehicle', ({ useVehicle }) => useVehicle.setState({ editing: true }))
    await t.page.locator('.vehicle-setup .vehicle-role', { hasText: 'Speed' }).first().getByRole('button', { name: 'What the numbers of Speed mean' }).click()
    const unit = t.page.locator('.meanings').getByLabel('Unit')
    await unit.fill('kmm/h')
    await unit.press('Enter')
    await t.page.waitForSelector('.meanings .error-text')
    await t.page.locator('.vehicle aside').evaluate((x) => { x.scrollTop += 120 }) // the text below the unit too
    return t.around('.meanings', 8)
  },

  // ------------------------------------------------------------------ AI
  'ai-find': async (t) => {
    await t.size(1240, 700)
    await t.open('vehicle', { lanes: ['VehicleSpeed'] })
    await t.page.fill('.explorer .search input', 'how hard the driver brakes')
    await t.page.click('.ai-find button')
    await t.page.waitForSelector('.ai-answer li')
    return t.around('.browser', 0)
  },
  'ai-waiting': async (t) => {
    await t.size(1240, 700)
    await t.page.route('**/ai/find', () => {}) // it never answers
    await t.open('vehicle', { lanes: ['VehicleSpeed'] })
    await t.page.fill('.explorer .search input', 'how hard the driver brakes')
    await t.page.click('.ai-find button')
    await t.page.waitForSelector('.ai-waiting .seconds:has-text("4 s")')
    return t.around(['.explorer .search', '.ai-answer'], 8)
  },
  assistant: async (t) => {
    await t.size(1440, 1000)
    await t.open('vehicle', { lanes: [['WheelSpeedFL', 'WheelSpeedFR'], 'BrakePressure'], view: [62, 72], bottom: 'assistant', list: false })
    await higher(t, 400)
    await analyzed(t)
  },
  'assistant-test': async (t) => {
    await t.size(1440, 1080)
    await t.open('country_road', { lanes: ['ACC_Status', 'Radar_Fail', 'EngineWarningLamp'], view: [50, 96], bottom: 'assistant', list: false })
    await higher(t, 480)
    await t.page.waitForSelector('.assistant-list')
    await t.page.waitForLoadState('networkidle')
    await t.page.locator('.assistant-list li button', { hasText: TEST_QUESTION }).first().click()
    await t.page.locator('.answer-report .tested').first().click()
    await t.page.locator('.steps details[open] pre').first().waitFor()
  },
  'assistant-back': async (t) => {
    await t.size(1240, 1080)
    // As it was in setup.mjs before the answer
    await t.page.route(/\/ai\/analyses$/, (route) => route.fulfill({ json: [t.asking] }))
    await t.page.route(`**/ai/analyses/${t.asking.id}`, (route) => route.fulfill({ json: t.asking }))
    await t.open('roadworks', { lanes: ['LKA_Status', 'AEB_Status'], view: [50, 90], bottom: 'assistant', list: false })
    await higher(t, 380)
    await t.page.locator('.assistant-list li button').first().click()
    await t.page.locator('.asked-back .tag', { hasText: 'The lane functions' }).click()
    await t.page.locator('.asked-back textarea').nth(1).fill('No. It is still the first windshield')
    return t.around('.bottom', 0)
  },
  'assistant-open': async (t) => {
    await t.size(1240, 900)
    await t.open('roadworks', { lanes: ['LKA_Status', 'Cam_Fail'], view: [50, 90], bottom: 'assistant', list: false })
    await higher(t, 400)
    await analyzed(t)
    const points = t.page.locator('.open-points')
    await points.getByRole('button', { name: 'Answer' }).first().click()
    await points.locator('textarea').fill('It had rained, and the windshield was dirty')
    await points.evaluate((x) => x.scrollIntoView({ block: 'center' }))
    return t.around('.open-points', 12)
  },
  'assistant-working': async ({ files, size }) => {
    await size(1240, 600)
    const question = { id: 'x', most_steps: 12, paused: false }
    await files('drives', { working: {
      'motorway.blf': [{ ...question, question: 'Why does the steering wheel vibrate at 120 km/h?', by: 'Bob Example', step: 4 }],
      'city.blf': [{ ...question, question: QUESTION, by: 'Carla Example', step: 2, paused: true }],
    } })
  },
  'assistant-talk': async (t) => {
    await t.size(1240, 800)
    await t.open('city', { lanes: ['LongAccel', 'BrakePressure'], view: [57, 64], bottom: 'assistant', list: false })
    await higher(t, 440)
    await analyzed(t)
    await t.page.locator('.assistant-answer').nth(1).locator('.answer-report').waitFor()
    await t.page.locator('.ask-next textarea').fill('Did the ABS help?')
    return t.around('.bottom', 0)
  },
  'assistant-report': async (t) => {
    await t.size(1240, 1500)
    await t.open('vehicle', { lanes: ['WheelSpeedFL', 'BrakePressure'], view: [62, 72], bottom: 'assistant', list: false })
    await analyzed(t)
    await t.button('Report').click()
    await t.page.frameLocator('.report-dialog iframe').locator('figure svg').waitFor({ timeout: 60_000 })
    return t.dialog()
  },
  'assistant-ask': async (t) => {
    await t.size(1320, 800)
    await t.open('vehicle', { lanes: ['WheelSpeedFL', 'BrakePressure'], view: [62, 72], bottom: 'assistant', list: false })
    await higher(t, 360)
    await t.button('New question').click()
    await withoutCode(t.page)
    await t.page.fill('#assistant-question', QUESTION)
    return t.around('.bottom', 0)
  },
  'assistant-skill': async (t) => {
    await t.size(1320, 860)
    await t.open('vehicle', { lanes: ['WheelSpeedFL', 'BrakePressure'], view: [62, 72], bottom: 'assistant', list: false })
    await higher(t, 420)
    await t.button('New question').click()
    await withoutCode(t.page)
    await t.page.getByRole('button', { name: 'Skill The assistant chooses' }).click()
    await t.page.locator('.choice-list:popover-open .at').waitFor()
    await t.page.getByRole('option', { name: /^Find out who brakes the car/ }).hover()
    await t.page.locator('.choice-details ol').waitFor()
    return t.around(['.ask-settings', '.choice-list:popover-open'], 12)
  },
  'assistant-ticket': async (t) => {
    await withTicket(t, 900, 380)
    return t.around('.bottom', 0)
  },
  'ticket-issues': async (t) => {
    await withTicket(t, 900, 480, 'BRAKE-152')
    await t.button('Find the issues').click()
    await t.page.getByRole('checkbox', { name: /front left wheel/ }).check()
    await t.page.getByRole('checkbox', { name: /rises about/ }).check()
    return t.around('.bottom', 0)
  },
  'assistant-tickets': async (t) => {
    await withTicket(t, 900, 330)
    await choose(t.page, 'Add a linked ticket', /BRAKE-98/)
    await t.button('Content of BRAKE-98 sent to the AI').waitFor()
    return t.around('.bottom', 0)
  },
  // The answer is that of the other pictures, as if it had begun with the tickets of tests/fake_jira.py.
  'ticket-answer': async (t) => {
    await t.size(1320, 900)
    const tickets = [
      { key: 'BRAKE-147', title: 'Front left wheel locks in a hard stop', status: 'In Progress', stage: 'doing' },
      { key: 'BRAKE-98', title: 'Wheel speed sensor has gaps', status: 'Done', stage: 'done' },
    ].map((x) => ({ ...x, url: `https://example.atlassian.net/browse/${x.key}` }))
    const read = tickets.map((ticket, i) => ({ id: `E${i + 1}`, title: 'Read the ticket', detail: ticket.key, why: 'The question belongs to this ticket.', state: 'done', text: '', signals: [], ranges: [], sources: [], recordings: [], places: [], logic: [], ticket }))
    const begun = (x) => {
      const later = JSON.parse(JSON.stringify(x).replace(/\bE(\d+)\b/g, (_, n) => `E${Number(n) + tickets.length}`))
      return { ...later, tickets, ...(x.steps && { steps: [...read, ...later.steps] }) }
    }
    await t.page.route(/\/ai\/analyses(\/[0-9a-f]+)?$/, async (route) => {
      const response = await route.fetch(), said = await response.json()
      await route.fulfill({ response, json: Array.isArray(said) ? said.map(begun) : begun(said) })
    })
    await t.open('vehicle', { lanes: ['WheelSpeedFL', 'BrakePressure'], view: [62, 72], bottom: 'assistant', list: false })
    await higher(t, 440)
    await analyzed(t)
    await t.page.locator('.answer-head + .answer-tags .ticket-key').first().waitFor()
    return t.around('.bottom', 0)
  },
  'ticket-text': async (t) => {
    await withTicket(t, 900)
    await t.button('Content sent to the AI').click()
    return t.around('.ticket-dialog[open]', 0)
  },
  'my-tokens': async (t) => {
    await myTokens(t, 'example.atlassian.net', 1100)
    await t.page.getByLabel('E-mail address in Jira').fill('ann@example.com')
    await t.page.getByLabel('Token', { exact: true }).fill('made-up-token-for-the-picture')
    await t.page.getByLabel('This token can only read').check()
    return t.around('.my-tokens-dialog', 0)
  },
  'jira-token-kept': async (t) => {
    await myTokens(t, 'jira.example.com/server01', 1150)
    await t.page.getByLabel('For all my browsers, until I delete it').check()
    await t.page.getByLabel('Token', { exact: true }).fill('made-up-token-for-the-picture')
    await t.page.getByLabel('I understand that this token can also change tickets').check()
    return t.around('.my-tokens-dialog', 0)
  },
  'knowledge-center': async ({ files, page, around, button, size }) => {
    await size(1240, 920)
    await files('drives')
    await button(/^Share( Whole team)?$/).click()
    await button('Knowledge Center').click()
    await page.waitForSelector('.hub-stats')
    return around('.knowledge-dialog', 0)
  },
  'knowledge-tried': async ({ files, page, around, button, size }) => {
    await size(1240, 1040)
    // What teams have said is invented.
    const said = (id, result, where, more) => ({ id, result, where, done: '', at: '2026-04-20T09:00:00Z', own: false, mine: false, earlier: false, hidden: false, ...more })
    await page.route(/\/attempts\?/, (route) => route.fulfill({ json: { seen: '2026-04-01T00:00:00Z', back: false, shared: true, attempts: [
      said('a', 'worked', 'Model A, summer tires', { mine: true, at: '2026-05-04T09:00:00Z' }),
      said('b', 'failed', 'Model B, winter tires below 0 °C'),
      said('c', 'worked', 'Model B, winter tires below 0 °C', { done: 'Winter tires with a tread of more than 6 mm', at: '2026-04-22T09:00:00Z' }),
      said('d', 'worked', 'Model A', { own: true, at: '2026-04-02T09:00:00Z' }),
    ] } }))
    await files('supplier')
    await button(/^Shared? ?/, false).first().click()
    await button('Knowledge Center').click()
    await page.locator('.hub-items button', { hasText: 'One front wheel locks' }).click()
    await page.waitForSelector('.attempts li')
    await page.locator('.attempts').scrollIntoViewIfNeeded()
    return around('.knowledge-dialog', 0)
  },
  'knowledge-issues': async ({ files, page, around, button, size }) => {
    await size(1240, 880)
    // The cases of other teams, which are invented. In the sample workspaces, no problem has come twice.
    const one = (id, title, local, level, recordings, solved, unsolved, fix) => ({ id, title, local, level, recordings, solved, unsolved, fix, cause: '' })
    const issue = (cause, cases, more) => ({ id: cases[0].id, cases: cases.map((x) => ({ ...x, cause })), total: cases.length, confirmed: false, contradictions: 0, alike: [], ...more })
    await page.route(/\/hub\/issues\?/, (route) => route.fulfill({ json: { judge: true, issues: [
      issue('The tire of this wheel was worn, so it had less grip.', [one('a', 'One front wheel locks before the other', true, 4, 3, 2, 0, 'New tires on both sides of the axle.'), one('b', 'ABS works on one side only', false, 3, 1, 0, 0, 'New tire at the front left.'), one('c', 'Car pulls to the right in a hard stop', false, 1, 0, 0, 0, '')],
        { teams: 3, recordings: 4, confirmed: true, alike: [{ id: 'd', title: 'Front wheel locks on a dry road', local: false, cause: 'The brake caliper at the front left did not open again.' }] }),
      issue('The gateway sends the wheel speeds too late after the wake-up.', [one('e', 'ESP lamp for two seconds after the start', false, 3, 1, 0, 1, 'Gateway software 4.2.'), one('f', 'Timeout of the wheel speeds in the first second', true, 1, 0, 0, 0, '')], { teams: 2, recordings: 1 }),
    ] } }))
    await files('drives')
    await button(/^Share( Whole team)?$/).click()
    await button('Knowledge Center').click()
    await button('Recurring problems').click()
    await page.waitForSelector('.hub-issue')
    return around('.knowledge-dialog', 0)
  },
  'knowledge-experience': async ({ files, page, around, button, size }) => {
    await size(1240, 1240)
    // Three invented cases, and what the AI could propose about them
    const one = (id, title, local, level, recordings, fix) => ({ id, title, local, level, recordings, solved: 0, unsolved: 0, fix, cause: 'The tire of this wheel was worn, so it had less grip.' })
    const point = (about, text, ...cases) => ({ about, text, cases })
    await page.route(/\/hub\/issues\?/, (route) => route.fulfill({ json: { judge: true, ai: true, issues: [{
      id: 'a', total: 3, teams: 3, recordings: 4, confirmed: true, contradictions: 0, alike: [], enough: true,
      cases: [one('a', 'One front wheel locks before the other', true, 4, 3, 'New tires on both sides of the axle.'), one('b', 'ABS works on one side only', false, 3, 1, 'New tire at the front left.'), one('c', 'Car pulls to the right in a hard stop', false, 1, 0, '')],
      experiences: [{ id: 'x', title: 'One wheel locks first because its tire is worn', checked: false, again: false, at: '2026-05-04T09:00:00Z', more: 0, points: [
        point('common', 'In a hard stop, one front wheel locks before the other, although both brakes get the same pressure.', 'a', 'b', 'c'),
        point('where', 'Seen on dry roads with Model A and Model B. No case says anything about wet roads.', 'a', 'b'),
        point('how', 'Compare WheelSpeedFL and WheelSpeedFR in the first second of the stop, then measure the tread of both tires.', 'a', 'b'),
        point('helps', 'New tires on both sides have worked. Nobody has said whether one new tire is enough.', 'a', 'b'),
      ] }],
    }] } }))
    await files('drives')
    await button(/^Share( Whole team)?$/).click()
    await button('Knowledge Center').click()
    await button('Recurring problems').click()
    await page.waitForSelector('.experience')
    return around('.knowledge-dialog', 0)
  },
  'knowledge-numbers': async ({ files, page, around, button, size }) => {
    await size(1240, 860)
    // A sample workspace has too few problems for a percentage, so these numbers are invented.
    const some = (problems, known, first, among_first, gaps, timed, hours) => ({ problems, known, first, among_first, gaps, timed, hours })
    const kept = (entries, cases, proved, reproduced, unread, old, shared, used, solved, unsolved) => ({ entries, cases, proved, reproduced, unread, old, shared, used, solved, unsolved })
    await page.route(/\/hub\/insights\?/, (route) => route.fulfill({ json: {
      admin: true, contradictions: 2, all: { ...some(64, 38, 21, 31, 9, 27, 5.4), ...kept(83, 41, 34, 8, 5, 6, 52, 29, 11, 2) },
      domains: [{ name: 'Chassis and brakes', ...some(31, 20, 13, 18, 2, 15, 3.2), ...kept(44, 25, 22, 6, 1, 2, 30, 19, 9, 1) }, { name: 'Network and diagnostics', ...some(22, 15, 7, 11, 3, 10, 8.5), ...kept(28, 13, 11, 2, 3, 4, 18, 9, 2, 1) }, { name: 'General', ...some(11, 3, 1, 2, 4, 2, 30), ...kept(11, 3, 1, 0, 1, 0, 4, 1, 0, 0) }],
      languages: [{ name: 'English and others', ...some(47, 29, 17, 25, 5, 20, 5) }, { name: 'German', ...some(17, 9, 4, 6, 4, 7, 6) }],
    } }))
    await files('drives')
    await button(/^Share( Whole team)?$/).click()
    await button('Knowledge Center').click()
    await button('Numbers').click()
    await page.waitForSelector('.hub-numbers')
    return around('.knowledge-dialog', 0)
  },
  'knowledge-check': async ({ files, page, around, button, size }) => {
    await size(1240, 700)
    await files('drives')
    await button(/^Share( Whole team)?$/).click()
    await button('Knowledge Center').click()
    await button('Awaiting review').click()
    await page.locator('.hub-items button', { hasText: 'Wake-up of the gateway' }).click()
    await page.waitForSelector('.hub-panel .notice li')
    return around('.knowledge-dialog', 0)
  },
  'knowledge-words': async ({ files, page, around, button, size }) => {
    await size(1240, 1130)
    await files('drives')
    await button(/^Share( Whole team)?$/).click()
    await button('Knowledge Center').click()
    await page.getByText('Organization policy').click()
    for (const [n, word, mode] of [[1, 'Example Trucks', 'local'], [2, 'PRJ-*', 'review']]) {
      await button('Add word').click()
      await page.getByLabel(`Word ${n}`, { exact: true }).fill(word)
      await page.getByLabel(`Sharing with word ${n}`).selectOption(mode)
    }
    await page.getByText('Organization policy').scrollIntoViewIfNeeded()
    await button('Save policy').scrollIntoViewIfNeeded()
    return around('.knowledge-dialog', 0)
  },
  knowledge: async ({ files, page, around, button, size }) => {
    await size(1240, 800)
    await files('drives')
    await button(/^Share( Whole team)?$/).click()
    await button('Knowledge').click()
    await page.waitForSelector('.knowledge-dialog[open] li')
    return around('.knowledge-dialog', 0)
  },
  'assistant-wrong': async (t) => {
    await t.size(1240, 900)
    await t.open('vehicle', { lanes: ['WheelSpeedFL', 'BrakePressure'], view: [62, 72], bottom: 'assistant', list: false })
    await higher(t, 480)
    await analyzed(t)
    await t.button('This was not it').first().click()
    await t.page.fill('.cause-wrong input', 'The tire is new, and it still happens')
    return t.around('.bottom', 0)
  },
  'assistant-code': async (t) => {
    await t.size(1440, 1160)
    await t.open('country_road', { lanes: ['FCW_Status', ['Radar_Fail', 'Cam_Fail']], view: [54, 72], p1: 61, bottom: 'assistant', list: false })
    await higher(t, 420)
    await analyzed(t)
    await t.page.waitForSelector('.logic li')
  },
  'assistant-code-step': async (t) => {
    await t.size(1440, 900)
    await t.open('country_road', { lanes: ['FCW_Status', ['Radar_Fail', 'Cam_Fail']], view: [54, 72], p1: 61, bottom: 'assistant', list: false })
    await higher(t, 300)
    await analyzed(t)
    await t.button('E7').first().click()
    await t.page.locator('.answer-steps .code-block-line', { hasText: 'CameraFailed' }).waitFor()
    return t.around('.bottom', 0)
  },
  'assistant-setters': async (t) => {
    await t.size(1440, 1160)
    await t.open('country_road', { lanes: ['FCW_Status', 'AEB_TTC', 'VehicleSpeed'], view: [48, 60], p1: 53.71, bottom: 'assistant', list: false })
    await higher(t, 560)
    await t.page.waitForSelector('.assistant-list')
    await t.page.waitForLoadState('networkidle')
    await t.page.locator('.assistant-list li button', { hasText: 'Which place' }).first().click()
    await t.page.waitForSelector('.setters .setter')
    await t.page.locator('.answer-report section', { hasText: 'Origin of the value' }).evaluate((x) => x.scrollIntoView())
  },
  'assistant-rule': async (t) => {
    await t.size(1440, 1120)
    await t.open('country_road', { lanes: ['FCW_Status', ['Radar_Fail', 'Cam_Fail']], bottom: 'assistant', list: false })
    await higher(t, 520)
    await t.page.waitForSelector('.assistant-list')
    await t.page.waitForLoadState('networkidle')
    await t.page.locator('.assistant-list li button', { hasText: 'ever report' }).first().click()
    await t.page.waitForSelector('.rule li')
    await t.page.locator('.answer-report section', { hasText: 'Rule and recording' }).evaluate((x) => x.scrollIntoView())
  },
  'assistant-requirements': async (t) => {
    await t.size(1440, 1240)
    await t.open('required', { lanes: [['WheelSpeedFL', 'WheelSpeedFR']], view: [62, 72], bottom: 'assistant', list: false })
    await higher(t, 300)
    await analyzed(t)
    await t.page.waitForSelector('.requirements li')
  },
  'assistant-requirements-searched': async (t) => {
    await t.size(1440, 1000)
    await t.open('required', { lanes: [['WheelSpeedFL', 'WheelSpeedFR']], view: [62, 72], bottom: 'assistant', list: false })
    await higher(t, 300)
    await analyzed(t)
    await t.page.locator('[data-step=E1] summary').click()
    await t.page.locator('.answer-steps').evaluate((x) => x.scrollIntoView())
  },
  'knowledge-requirements': async (t) => {
    await knowledge(t, 900, 'supplier')
    await t.page.locator('.knowledge-dialog .entry:not(:has(.outdated))', { hasText: 'Brake requirements' }).click()
    await t.page.waitForSelector('.knowledge-entry .text h4')
    return t.around('.knowledge-dialog[open]', 0)
  },
  'knowledge-tickets': async (t) => {
    await knowledge(t, 1000, 'supplier')
    await t.page.locator('.knowledge-dialog .entry', { hasText: 'Jira tickets 2026' }).click()
    await t.page.waitForSelector('.knowledge-entry .text h4')
    return t.around('.knowledge-dialog[open]', 0)
  },
  'ticket-cases': async (t) => {
    await knowledge(t, 1100, 'supplier')
    await t.page.locator('.knowledge-dialog .entry', { hasText: 'Jira tickets 2026' }).click()
    await t.button('Find cases in tickets').click()
    const find = t.page.locator('.ticket-find button')
    if (await find.waitFor({ timeout: 3000 }).then(() => true, () => false)) await find.click()
    await t.page.locator('.conflict').nth(1).waitFor()
    return t.around('.knowledge-dialog[open]', 0)
  },
  // The repository of the ticket is invented, so what the server says about its change is too.
  'ticket-changes': async (t) => {
    await t.page.route('**/api/v1/knowledge/*/cases', async (route) => {
      if (route.request().method() !== 'GET') return route.continue()
      const x = await (await route.fetch()).json()
      const radar = x.groups.find((y) => y.title.startsWith('Radar'))
      if (radar) {
        radar.changes = [{ url: radar.links[0].url, name: 'front-radar #212', files: 3, why_not: '' }]
        radar.case.fix += '\nIn the source code: Radome_Run now switches the heater on when Temp_Valid is false. Before, it waited for the first message of the outside temperature.'
      }
      return route.fulfill({ json: { ...x, code: true, waiting: Math.max(x.waiting, 1), groups: radar ? [radar] : x.groups } })
    })
    await knowledge(t, 1000, 'supplier')
    await t.page.locator('.knowledge-dialog .entry', { hasText: 'Jira tickets 2026' }).click()
    await t.button('Find cases in tickets').click()
    await t.page.getByText('The AI has read the change').waitFor()
    await t.page.getByText('The AI has read the change').scrollIntoViewIfNeeded()
    return t.around('.knowledge-dialog[open]', 0)
  },
  'ticket-fix': async (t) => {
    const url = 'https://github.example.com/adas/front-radar/pull/212'
    const code = `@@ -40,7 +40,7 @@ void Radome_Run(void)
 {
   /* defrost the cover of the sensor */
-  if (Temp_Valid && (Temp_Outside < RADOME_LIMIT))
+  if (!Temp_Valid || (Temp_Outside < RADOME_LIMIT))
   {
     Radome_SetHeater(TRUE, HEATER_FULL_POWER);
   }`
    await t.page.route('**/api/v1/knowledge/*/fix', (route) => route.fulfill({ json: [
      { name: 'front-radar #212', path: '', text: 'Heat when the temperature is not known\n\nThe heater of the radome was off.' },
      { name: 'front-radar #212', path: 'src/Radome.c', text: code },
    ] }))
    await t.page.route(/\/attempts\?/, (route) => route.fulfill({ json: { seen: '2026-04-01T00:00:00Z', back: false, shared: false, attempts: [] } }))
    await t.page.route(/\/api\/v1\/knowledge\/[0-9a-f]{32}$/, async (route) => {
      const x = await (await route.fetch()).json()
      const from_tickets = { keys: ['VEH-2041', 'VEH-2077'], count: 2, links: [{ url, key: 'VEH-2041', code: true }], document: x.id, files: 1 }
      return route.fulfill({ json: { ...x, kind: 'case', title: 'Radar blind after a cold start', filename: null, pages: null, pattern: null, evidence: null, seen_in: 0, sightings: [], details: {
        symptom: 'FrntRdr_Blind is 1 for about 40 s after a start in the frost.', cause: 'The heater of the radome was off, because the temperature was not known.',
        fix: 'In the source code: Radome_Run now switches the heater on when Temp_Valid is false.', from_tickets,
      } } })
    })
    await knowledge(t, 1000, 'supplier')
    await t.page.locator('.knowledge-dialog .entry', { hasText: 'Jira tickets 2026' }).click()
    await t.page.getByText('Code of the fix').click()
    await t.page.locator('.fix-code').nth(1).waitFor()
    await t.page.locator('.fix-code').nth(1).scrollIntoViewIfNeeded()
    return t.around('.knowledge-dialog[open]', 0)
  },
  'requirement-status': async (t) => {
    await knowledge(t, 900, 'supplier')
    await t.page.locator('.knowledge-dialog .entry', { hasText: 'Sensor requirements' }).click()
    await t.button('Choose the column').click()
    await t.page.getByLabel('What the assistant does with Not agreed').selectOption({ label: 'Leave it out' })
    return t.around('.knowledge-dialog[open]', 0)
  },
  'examples-code': async (t) => {
    await t.size(1240, 880)
    await t.open('sample', { lanes: ['FCW_Status', 'AEB_TTC'], view: [48, 60], p1: 53.71, bottom: 'assistant', list: false })
    await higher(t, 360)
    await withoutCode(t.page)
    await choose(t.page, /^Source code/, /^2\.4\.1/, 'Driver assistance')
    await t.page.fill('#assistant-question', PLACE_QUESTION)
    await t.page.locator('.ask-row b', { hasText: 'Parts of the source code' }).waitFor()
    return t.around('.bottom', 0)
  },
  'assistant-projects': async (t) => {
    await t.size(1240, 1080)
    await t.page.route('**/api/v1/code?*', async (route) => {
      const response = await route.fetch(), all = await response.json()
      await route.fulfill({ response, json: [...all, { ...all[0], id: 'b'.repeat(32), project: 'Radar control', version: '1.8' }, { ...all[0], id: 'c'.repeat(32), project: 'Brake control', version: '5.2' }] })
    })
    await t.open('country_road', { lanes: ['FCW_Status', ['Radar_Fail', 'Cam_Fail']], view: [54, 72], p1: 61, bottom: 'assistant', list: false })
    await higher(t, 360)
    await t.button('New question').click()
    await withoutCode(t.page)
    await choose(t.page, /^Source code/, /^2\.4\.1/, 'Driver assistance')
    await choose(t.page, 'Add another project', /^1\.8/, 'Radar control')
    await t.page.locator('.ask-code .icon-button').nth(1).waitFor()
    await t.page.fill('#assistant-question', 'Why does the FCW report a fault from 60 s on? Is the reason in the radar or in the driver assistance?')
    return t.around('.bottom', 0)
  },
  'code-names': async (t) => {
    await t.size(1240, 860)
    await t.open('country_road', { lanes: ['FCW_Status'], bottom: 'assistant', list: false })
    await t.button('Source code').click()
    await t.page.locator('.code-dialog[open] .entry').first().click()
    await t.page.fill('.code-find input', 'Fcw_CheckAhead')
    await t.page.locator('.code-hits > button', { hasText: 'Fcw_CheckAhead' }).first().click()
    await t.page.locator('.code-line.marked').waitFor()
    await t.page.locator('.code-line [data-name="Fcw_State_en"]').first().click()
    await t.page.locator('.code-hits h4', { hasText: 'use it' }).waitFor()
    await t.page.locator('.code-hits > button', { hasText: 'Fcw/Fcw.c:30' }).click()
  },
  'code-beside': async (t) => {
    await t.size(1440, 900)
    await t.open('country_road', { lanes: ['FCW_Status', ['Radar_Fail', 'Cam_Fail'], 'AEB_TTC'], view: [54, 72], p1: 61, bottom: 'assistant', list: false })
    await t.page.waitForLoadState('networkidle')
    await t.page.locator('.assistant-list li button', { hasText: 'The camera works' }).first().click()
    await t.page.locator('.code-place', { hasText: 'Fcw.c:10' }).first().click()
    await t.page.locator('.code-line.marked').waitFor()
    // Meadas would remember this choice, but the other pictures show the code in a window.
    await t.page.route('**/api/v1/settings/code-beside', (route) => route.fulfill({ status: 204 }))
    await t.page.getByLabel('Show it next to the graph').click()
    await t.page.evaluate(() => localStorage.removeItem('code-beside'))
    await t.page.fill('.code-pane .code-find input', 'Fcw_State_en')
    await t.page.locator('.code-pane .code-hits > button', { hasText: 'Fcw_MainFunction' }).click()
    await t.page.locator('.code-pane .code-value', { hasText: 'Fault' }).first().waitFor()
  },
  'code-values': async (t) => {
    await t.size(1240, 860)
    await t.open('country_road', { lanes: ['FCW_Status', ['Radar_Fail', 'Cam_Fail'], 'AEB_TTC'], view: [54, 72], p1: 61, list: false })
    await t.page.locator('.legend-row', { hasText: 'FCW_Status' }).click({ button: 'right' })
    await t.button('Show in the source code').click()
    await t.page.locator('.code-signal', { hasText: 'at P1' }).waitFor()
    await t.page.locator('.code-hits > button', { hasText: 'Fcw/Fcw.c:69' }).click()
    await t.page.locator('.code-value', { hasText: 'Fault' }).first().waitFor()
    return t.around('.code-dialog[open]', 0)
  },
  'code-compare': async (t) => {
    await t.size(1240, 860)
    await t.open('country_road', { lanes: ['FCW_Status', ['Radar_Fail', 'Cam_Fail']], view: [54, 72], bottom: 'assistant', list: false })
    await t.button('Source code').click()
    await t.page.locator('.code-dialog[open]').getByRole('button', { name: 'Compare' }).first().click()
    await t.page.locator('.code-hits button', { hasText: 'Radar_Fail' }).first().click()
    await t.page.locator('.code-line.minus').first().waitFor()
    return t.around('.code-dialog[open]', 0)
  },
  'signal-in-code': async (t) => {
    await t.size(1240, 860)
    await t.open('country_road', { lanes: ['FCW_Status', ['Radar_Fail', 'Cam_Fail']], view: [54, 72], p1: 61, list: false })
    await t.page.locator('.legend-row', { hasText: 'FCW_Status' }).click({ button: 'right' })
    await t.button('Show in the source code').waitFor()
    return t.around('.style-panel', 12)
  },
  'code-search': async (t) => {
    await t.size(1240, 860)
    await t.open('country_road', { lanes: ['FCW_Status'], bottom: 'assistant', list: false })
    await t.button('Source code').click()
    await t.page.locator('.code-dialog[open] .entry').first().click()
    await t.page.fill('.code-find input', 'FCW_Status Fcw_State_en')
    await t.page.locator('.code-hits > button', { hasText: 'Fcw_MainFunction' }).click()
    await t.page.waitForSelector('.code-line.marked')
    return t.around('.code-dialog[open]', 0)
  },
  'code-share': async ({ files, page, around, button, size }) => {
    await size(1240, 800)
    await files('drives')
    await button('Source code').click()
    await page.locator('.code-shares').waitFor()
    await page.locator('.code-project').getByRole('button', { name: 'Share', exact: true }).click()
    await page.locator('.code-share select').waitFor()
    return around('.code-dialog[open]', 0)
  },
  'code-elsewhere': async ({ files, page, around, button, size }) => {
    await size(1240, 700)
    await files('engine')
    await button('Source code').click()
    await page.getByLabel('Use from another workspace').waitFor()
    return around('.code-dialog[open]', 0)
  },
  'code-import': async ({ files, page, around, button, size }) => {
    await size(1240, 800)
    await files('drives')
    await button('Source code').click()
    await page.waitForSelector('.code-dialog[open] .entry')
    const chosen = page.waitForEvent('filechooser')
    await button('Import a folder').click()
    await (await chosen).setFiles(SOFTWARE)
    await page.getByLabel('Project').fill('Driver assistance')
    await page.getByLabel('Version').fill('2.5.0')
    return around('.code-dialog[open]', 0)
  },
  'code-history': async (t) => {
    const { page, button, files, around } = t
    await files('drives')
    // The answers that the server gives after it has asked GitHub. The repositories are invented.
    await page.route('**/code/repository/folders*', (route) => {
      const { address, ref } = route.request().postDataJSON()
      return route.fulfill({ json: { address, ref: ref || 'main', commit: '4be1c7d2'.repeat(5), project: 'software', version: '1', folder: '', folders: [{ path: '', files: ['Main.c'] }], skipped: {}, modules: [] } })
    })
    await button('Source code').click()
    await button('Import from GitHub or Bitbucket').click()
    const field = page.getByRole('combobox', { name: 'Address of the repository' })
    for (const [address, ref] of [['https://bitbucket.org/example/gateway', ''], ['https://github.com/example/brake-control', 'v3.1'], ['https://github.com/example/vehicle-software/tree/main/projects/driver-assistance', 'v2.4']]) {
      await field.fill(address)
      await page.getByRole('combobox', { name: 'Branch, tag or commit' }).fill(ref)
      await button('Show the folders').click()
      await button('Change').click()
    }
    await field.fill('')
    await page.getByRole('combobox', { name: 'Branch, tag or commit' }).fill('')
    await field.click()
    await page.locator('.history-list > div').first().hover()
    return around('.code-dialog[open]', 0)
  },
  'code-repository': async ({ files, page, around, button, size }) => {
    await size(1240, 960)
    await files('drives')
    // The answer that the server gives after it has asked GitHub. The repository is invented.
    const some = (prefix, n, type = 'c') => Array.from({ length: n }, (_, i) => `${prefix}_${i + 1}.${type}`)
    const folders = {
      '': ['CMakeLists.txt', 'README.md'], docs: some('Guide', 6, 'md'), 'libs/com-stack': some('Com', 31), 'libs/common/inc': some('Std', 14, 'h'),
      'projects/brake-control': some('Brake', 11),
      'projects/driver-assistance/Aeb': ['Aeb.c', 'Aeb.h'], 'projects/driver-assistance/Cfg': ['Assist_Cfg.h', 'Assist_Types.h'], 'projects/driver-assistance/Com': ['Assist_Com.c', 'Assist_Com.xml'],
      'projects/driver-assistance/Fcw': ['Fcw.c', 'Fcw.h'], 'projects/driver-assistance/test': some('Test', 5), 'projects/steering': some('Steering', 24), tools: some('build', 9, 'py'),
    }
    await page.route('**/code/repository/folders*', (route) => route.fulfill({ json: {
      address: 'https://github.com/example/vehicle-software', ref: 'main', commit: '4be1c7d2'.repeat(5), project: 'vehicle-software', version: '2026-03-04 4be1c7d2',
      folder: 'projects/driver-assistance', folders: Object.entries(folders).map(([path, files]) => ({ path, files })), skipped: { 'no source files': 48 }, modules: [{ path: 'libs/com-stack', commit: '9d2f60ab'.repeat(5), address: 'https://github.com/example/com-stack', why: '', needs_token: false }],
    } }))
    await button('Source code').click()
    await button('Import from GitHub or Bitbucket').click()
    await page.getByRole('combobox', { name: 'Address of the repository' }).fill('https://github.com/example/vehicle-software/tree/main/projects/driver-assistance')
    await button('Show the folders').click()
    const row = (name) => page.getByRole('treeitem', { name, exact: true })
    await row('libs').click()
    await row('common/inc').getByRole('checkbox').click()
    await row('Com').click()
    await row('test').hover()
    await row('test').getByRole('button', { name: 'Exclude' }).click()
    await page.getByLabel('Exclude', { exact: true }).fill('*.xml,')
    await page.getByRole('textbox', { name: 'Project', exact: true }).fill('Driver assistance')
    await row('Aeb').hover()
    return around('.code-dialog[open]', 0)
  },
  'code-submodules': async ({ files, page, around, button, size }) => {
    await size(1240, 960)
    await files('drives')
    // The answer that the server gives after it has asked GitHub. The repositories are invented.
    const some = (prefix, n, type = 'c') => Array.from({ length: n }, (_, i) => `${prefix}_${i + 1}.${type}`)
    const folders = { '': ['CMakeLists.txt', 'README.md'], 'libs/com-stack': some('Com', 31), 'libs/common/inc': some('Std', 14, 'h'), 'projects/brake-control': some('Brake', 11), 'projects/driver-assistance': some('Assist', 17) }
    const module = (path, commit, address, why = '') => ({ path, commit: commit.repeat(5), address: `https://github.com/${address}`, why, needs_token: !!why })
    await page.route('**/code/repository/folders*', (route) => route.fulfill({ json: {
      address: 'https://github.com/example/vehicle-software', ref: 'main', commit: '4be1c7d2'.repeat(5), project: 'vehicle-software', version: '2026-03-04 4be1c7d2', folder: '',
      folders: Object.entries(folders).map(([path, files]) => ({ path, files })), skipped: {},
      modules: [module('libs/com-stack', '9d2f60ab', 'example/com-stack'), module('libs/radar', '71c0e5d4', 'example-radar/radar-core', 'There is no such repository, or the token may not read it, or has expired.')],
    } }))
    await button('Source code').click()
    await button('Import from GitHub or Bitbucket').click()
    await page.getByRole('combobox', { name: 'Address of the repository' }).fill('https://github.com/example/vehicle-software')
    await button('Show the folders').click()
    const row = (name) => page.getByRole('treeitem', { name, exact: true })
    await row('libs').click()
    await row('projects').click()
    await row('driver-assistance').getByRole('checkbox').click()
    await row('com-stack').getByRole('checkbox').click()
    await page.getByLabel('Token for github.com/example-radar/radar-core').scrollIntoViewIfNeeded()
    await page.getByText('Include only').hover()
    return around('.code-dialog[open]', 0)
  },
  'known-problem': async (t) => {
    await t.size(1240, 620)
    await t.open('vehicle', { lanes: [['WheelSpeedFL', 'WheelSpeedFR'], 'BrakePressure'], view: [62, 72], bottom: null, list: false, known: true })
    await t.page.waitForSelector('.known-problems li')
  },
  'knowledge-fit': async (t) => {
    await t.size(1240, 1100)
    // The sample recordings have no diagnostics of the same control unit, so these lines are invented.
    await t.page.route(/\/knowledge\/found\/\w+\/\w+/, (route) => route.fulfill({ json: [
      { about: 'Vehicle', says: 'same', text: 'the recording of the case is in a folder with the same tags' },
      { about: 'Control unit', says: 'unknown', text: 'the files do not say which control unit has sent the signals' },
      { about: 'Version', says: 'other', text: '0x7A8 had the software version 0411 in the case, and 0412 here' },
      { about: 'Signals', says: 'partly', text: '3 of 4 are here, not here: WheelSlipFL' },
      { about: 'Trouble codes', says: 'same', text: 'C0035 is here too' },
    ] }))
    await t.open('vehicle', { lanes: [['WheelSpeedFL', 'WheelSpeedFR'], 'BrakePressure'], view: [62, 72], bottom: null, list: false, known: true })
    await t.page.waitForSelector('.known-problems li')
    await t.button('Read case').click()
    await t.page.waitForSelector('.fit li')
    await t.page.waitForSelector('.related li')
    await t.page.locator('.fit').evaluate((x) => x.scrollIntoView({ block: 'center' }))
    return t.around('.fit')
  },
  'case-pattern': async (t) => {
    await t.size(1240, 1360)
    await t.open('vehicle', { lanes: ['WheelSpeedFL', 'WheelSpeedFR'], bottom: 'events', list: false, panels: events([condition('WheelSpeedFL', '<', 10), condition('WheelSpeedFR', '>', 12)]) })
    await t.button('Save as case').click()
    const texts = ['One front wheel locks before the other', 'In a hard stop only one front wheel locks, and the ABS works several times.', 'The tire of this wheel was worn, so it had less grip.',
      'With the front wheels swapped, the right wheel locked first.', 'The brake: both front wheels got the same pressure.', 'New tires on both sides of the axle.', 'When only one wheel locks, measure the tread of both tires first.']
    for (const [i, text] of texts.entries()) await t.page.getByRole('textbox', { name: ['Title', 'Symptom', 'Cause', 'How it was proved', 'What it was not', 'Fix', 'Lesson learned'][i] }).fill(text)
    return t.around('.knowledge-dialog[open]', 0)
  },
  'ask-back': async (t) => {
    await t.size(1240, 620)
    // It only asks after half a day, so this answer is invented.
    const causes = ['Less grip at the front left wheel', 'The driver and the EBA brake harder than the road allows']
    await t.files('drives', { asks: { id: 'x', workspace_id: '', measurement_id: 'x', filename: 'vehicle.blf', question: QUESTION, created_at: new Date(Date.now() - 2 * 86_400_000).toISOString(), causes: causes.map((title, number) => ({ number, title })), said: '' } })
    await t.page.waitForSelector('.ask-back')
  },
  'assistant-learned': async (t) => {
    await t.size(1240, 900)
    await t.open('vehicle', { lanes: [['WheelSpeedFL', 'WheelSpeedFR']], view: [62, 72], bottom: 'assistant', list: false })
    await higher(t, 300)
    await analyzed(t)
    await t.page.locator('.lessons').evaluate((x) => x.scrollIntoView({ block: 'center' }))
    return t.around('.bottom', 0)
  },
  'case-click': async (t) => {
    await knowledge(t, 1180)
    await t.page.locator('.knowledge-dialog .entry', { hasText: 'only one sensor has failed' }).click()
    await t.page.waitForSelector('.proof')
    await t.page.waitForSelector('.related li') // it comes a moment later, and the dialog grows
    return t.around('.knowledge-dialog[open]', 0)
  },
  'case-form': async (t) => {
    await SCENES['case-click'](t)
    await t.size(1280, 1180)
    await t.button('Edit text').click()
    await t.page.waitForSelector('.proof-step')
    await t.button('Write it with AI').click()
    await t.page.waitForSelector('.proposals li')
    return t.around('.knowledge-dialog[open]', 0)
  },
  'case-more': async (t) => {
    await SCENES['case-form'](t)
    await t.page.locator('.proposals input[type=checkbox]').first().check()
    await t.page.locator('.proposals').evaluate((x) => x.scrollIntoView({ block: 'end' }))
    return t.around('.knowledge-dialog[open]', 0)
  },
  'knowledge-learn': async (t) => {
    await t.size(1240, 900)
    await t.open('vehicle', { lanes: ['WheelSpeedFL', 'WheelSpeedFR'], bottom: 'assistant', list: false })
    await higher(t, 400)
    await analyzed(t)
    await t.button('Find rules and terms').click()
    await t.page.waitForSelector('.proposals li')
    for (const i of [0, 1]) await t.page.locator('.proposals input[type=checkbox]').nth(i).check()
    return t.around('.knowledge-dialog[open]', 0)
  },
  'knowledge-similar': async (t) => {
    await knowledge(t, 900)
    await t.button('New rule').click()
    await t.page.getByLabel('Title').fill('Battery voltage while driving')
    await t.page.getByRole('textbox', { name: 'Rule' }).fill('BatteryVoltage must stay above 12 V while the engine runs.')
    await t.page.waitForSelector('.similar-entries')
    return t.around('.knowledge-dialog[open]', 0)
  },
  'assistant-together': async (t) => {
    await t.size(1440, 1000)
    await t.open('motorway', { lanes: ['LongAccel', 'ACC_AccelRequest', 'BrakePressure'], view: [55, 75], bottom: 'assistant', list: false })
    await higher(t, 400)
    await analyzed(t)
    await t.page.locator('[data-step=E5] summary').click()
  },
  skills: async (t) => {
    await knowledge(t, 760)
    await t.button('Skills').click()
    await t.page.waitForSelector('.skills li')
    await t.page.mouse.move(2, 2)
    return t.around('.knowledge-dialog', 0)
  },
  skill: async (t) => {
    await t.size(1240, 900)
    await t.open('motorway', { lanes: ['LongAccel', 'BrakePressure'], bottom: 'assistant', list: false })
    await t.button('New question').click()
    await choose(t.page, /^Skill/, /^Find out who brakes the car/)
    await t.button('Content').click()
    await t.page.waitForSelector('.skill-state')
    return t.around('.knowledge-dialog[open]', 0)
  },
  'skills-wrong': async (t) => {
    const case_ = (id, title) => ({ id, title })
    const row = (id, question, filename, day, said, solved, skills = []) => ({ id, question, filename, by: 'Bob Example', created_at: `2026-03-${day}T10:20:00Z`, said, named: false, case: solved, skills })
    await t.page.route('**/api/v1/skills/wrong-answers*', (route) => route.fulfill({ json: [
      row('a', 'Why does the steering wheel vibrate at 120 km/h?', 'motorway.blf', '12', ['The front wheels are not balanced'], case_('x', 'Flat spot on a front tire after a hard stop')),
      row('b', 'Why does the car shake when it brakes from high speed?', 'city.blf', '10', ['The front wheels are not balanced', 'The road was rough'], case_('y', 'A brake disc with uneven thickness')),
      row('c', 'Why was the cruise control off after the tunnel?', 'country_road.blf', '05', ['The driver has pressed the brake'], case_('z', 'The camera was blind for some seconds'), [case_('s', 'Find out why a function switches off')]),
    ] }))
    await knowledge(t, 700)
    await t.button('Skills').click()
    await t.button('Learn from incorrect answers').click()
    for (const i of [0, 1]) await t.page.locator('.questions input[type=checkbox]').nth(i).check()
    await t.page.mouse.move(2, 2)
    return t.around('.knowledge-dialog', 0)
  },
  'skill-form': async (t) => {
    await knowledge(t, 860)
    await t.button('Skills').click()
    await t.page.locator('.skills .entry', { hasText: 'Find out who brakes the car' }).click()
    await t.button('Change this skill').click()
    await t.page.waitForSelector('[aria-label="Steps of the assistant"]')
    return t.around('.knowledge-dialog', 0)
  },
  'knowledge-case': async ({ page, around, ...t }) => {
    await knowledge({ page, ...t }, 1220)
    await page.locator('.knowledge-dialog .entry', { hasText: 'One front wheel locks' }).click()
    await page.waitForSelector('.sightings')
    await page.waitForSelector('.related li')
    return around('.knowledge-dialog', 0)
  },
  'knowledge-domains': async (t) => {
    await knowledge(t, 860)
    await t.button('Domains').click()
    await t.page.waitForSelector('.knowledge-domains li')
    return t.around('.knowledge-dialog', 0)
  },
  'knowledge-sort': async (t) => {
    // The AI has sorted all of them already. Here, they look as if they were written before that.
    const list = '**/knowledge?workspace=*'
    await t.page.route(list, async (route) => {
      const response = await route.fetch()
      await route.fulfill({ response, json: (await response.json()).map((x) => ({ ...x, domain: null })) })
    })
    await knowledge(t, 900)
    await t.button('Domains').click()
    await t.button('Sort with AI').click()
    await t.page.waitForSelector('.sorting details')
    await t.page.unroute(list)
    return t.around('.knowledge-dialog', 0)
  },
  'knowledge-overview': async ({ page, around, button, ...t }) => {
    await knowledge({ page, button, ...t }, 1360)
    await button('Overview').click()
    await page.waitForSelector('.knowledge-overview')
    return around('.knowledge-dialog', 0)
  },
  'knowledge-graph': async (t) => {
    await knowledge(t, 1060)
    await t.button('Connections').click()
    await t.page.getByLabel('Search the connections').fill('tire')
    await t.page.locator('.connections .entry', { hasText: 'The tire of this wheel was worn' }).click()
    await t.page.waitForSelector('.knowledge-graph')
    return t.around('.knowledge-dialog', 0)
  },
  'knowledge-conflicts': async (t) => {
    await t.page.route(/\/graph\/conflicts\?workspace=\w+$/, (route) => route.fulfill({ json: t.conflicts }))
    await knowledge(t, 640)
    await t.button(/^Contradictions/, false).click()
    await t.page.waitForSelector('.conflict')
    return t.around('.knowledge-dialog', 0)
  },
  'knowledge-archive': async ({ page, around, button, ...t }) => {
    await knowledge({ page, button, ...t }, 800)
    await button(/^Archive/, false).click()
    await page.waitForSelector('.knowledge-list li')
    return around('.knowledge-dialog', 0)
  },
  'archived-answer': async ({ page, around, button, ...t }) => {
    await knowledge({ page, button, ...t }, 900)
    await button(/^Archive/, false).click()
    await page.locator('.knowledge-dialog .entry', { hasText: 'third brake test' }).click()
    await page.waitForSelector('.archived')
    return around('.knowledge-dialog', 0)
  },
  'open-questions': async ({ files, page, around, button, size }) => {
    await size(1240, 800)
    await files('drives')
    await button(/^Share( Whole team)?$/).click()
    await button('Knowledge').click()
    await page.getByRole('button', { name: /^Open questions/ }).click()
    await page.waitForSelector('.questions li')
    return around('.knowledge-dialog', 0)
  },
  'standard-questions': async ({ files, page, around, button, size }) => {
    await size(1240, 860)
    await files('drives')
    await button(/^Share( Whole team)?$/).click()
    await button('Knowledge').click()
    await button('Standard questions').click()
    await page.waitForSelector('.standard-tests')
    return around('.knowledge-dialog', 0)
  },
  'standard-test': async ({ files, page, around, button, size }) => {
    await size(1240, 960)
    await files('drives')
    await button(/^Share( Whole team)?$/).click()
    await button('Knowledge').click()
    await button('Standard questions').click()
    await page.locator('.standard-tests .link').first().click()
    await page.locator('.answers summary').nth(1).click()
    return around('.knowledge-dialog', 0)
  },
  'knowledge-add': async ({ files, page, around, button, size }) => {
    await size(1240, 800)
    await files('drives')
    await button(/^Share( Whole team)?$/).click()
    await button('Knowledge').click()
    const folder = join(BUILD, 'Specifications')
    for (const [i, name] of ['Brakes', 'Steering', 'Battery', 'Charging', 'Doors', 'Lights'].entries()) {
      const place = join(folder, i < 4 ? 'Model A' : 'Model B', `Release ${i % 2 ? 5 : 4}`)
      mkdirSync(place, { recursive: true })
      writeFileSync(join(place, `${name}.md`), `# ${name}\n${'An example. '.repeat(20_000)}`)
    }
    const chosen = page.waitForEvent('filechooser')
    await button('Add a folder').click()
    await (await chosen).setFiles(folder)
    await page.waitForSelector('.knowledge-form')
    return around('.knowledge-dialog', 0)
  },
  'learned-signals': async ({ files, page, around, button, size }) => {
    await size(1240, 800)
    await files('drives')
    await button(/^Share( Whole team)?$/).click()
    await button('Learned signals').click()
    await page.waitForSelector('.learned-dialog[open] tbody tr')
    return around('.learned-dialog', 0)
  },

  // ------------------------------------------------------------------ feedback
  feedback: async ({ files, open, size, page, button, dialog }) => {
    await size(1240, 800)
    await requests(page, 'Bob Example')
    await open('mf4', { lanes: ['EngineSpeed', 'VehicleSpeed', 'EngineState', 'KnockSensor'] })
    const picture = await page.screenshot()
    await files('drives')
    await button(/^Feedback/, false).click()
    await page.getByLabel('Pictures').setInputFiles({ name: 'export.png', mimeType: 'image/png', buffer: picture })
    await page.getByLabel('Title').fill('The export stops at 80%')
    await page.locator('.feedback-dialog textarea').fill('I have exported four signals of vehicle.blf as CSV. The bar stops at 80%, and nothing is saved.\nI expected a file.')
    return dialog()
  },
  'feedback-requests': async ({ size, page, around }) => {
    await size(1240, 500)
    await requests(page, 'Bob Example')
    await page.goto(`${WEB}/#/feedback`)
    await page.waitForSelector('.feedback-title')
    return around(['.appbar', '.feedback-page main'], 0)
  },
  'feedback-board': async ({ size, page }) => {
    await size(1400, 560)
    await requests(page)
    await page.goto(`${WEB}/#/feedback/board`)
    await page.waitForSelector('.board-card')
  },
  'feedback-request': async ({ open, size, page, dialog }) => {
    await size(1240, 900)
    await open('mf4', { lanes: ['EngineSpeed', 'VehicleSpeed', 'EngineState', 'KnockSensor'] })
    const [first] = await requests(page, undefined, await page.screenshot())
    await page.goto(`${WEB}/#/feedback/board/${first.number}`)
    await page.waitForSelector('.request li')
    return dialog()
  },

  // ------------------------------------------------------------------ teams
  // Carla has never signed in before, so Carla is in no team. Nothing is sent, else its number would be in other pictures.
  team: async (t) => {
    const page = await as(t, 'Carla Example', 780)
    await page.getByRole('button', { name: 'Join a team' }).first().click()
    await page.waitForSelector('.plans')
    return { page }
  },
  'join-team': async (t) => {
    const page = await as(t, 'Carla Example', 780)
    await page.route('**/api/v1/teams', (route) => route.fulfill({ json: report().teams }))
    await page.getByRole('button', { name: 'Join a team' }).first().click()
    await page.locator('.plans').getByRole('button', { name: 'Join a team' }).click()
    await page.getByRole('radio', { name: 'Vehicle dynamics' }).check()
    await page.getByLabel('Reason for joining').fill('Brake tests of the new prototype. I need the winter drives.')
    return { page, ...(await t.aroundIn(page, ['.team-dialog[open]'], 0)) }
  },
  'create-team': async (t) => {
    const page = await as(t, 'Carla Example', 780)
    await page.getByRole('button', { name: 'Join a team' }).first().click()
    await page.getByRole('button', { name: 'Create a team' }).click()
    await page.getByLabel('Name', { exact: true }).fill('Prototypes')
    await page.getByLabel('Cost center').fill('4830')
    await page.getByLabel('Description').fill('Brake tests of the new prototype, and its first drives')
    return { page, ...(await t.aroundIn(page, ['.team-dialog[open]'], 0)) }
  },
  'team-request': async (t) => {
    const page = await as(t, 'Carla Example', 780)
    const request = { team: 'Vehicle dynamics', new: false, cost_center: '', reason: 'Brake tests of the new prototype. I need the winter drives.', state: 'waiting', answer: '', unseen: false, created_at: new Date().toISOString(), decided_at: null, decided_by: null }
    await page.route('**/teams/mine', async (route) => route.fulfill({ json: { ...(await (await route.fetch()).json()), request } }))
    await page.reload()
    await page.goto(`${WEB}/#/team`)
    await page.waitForSelector('.request-state')
    return { page, ...(await t.aroundIn(page, ['.team-dialog[open]'], 0)) }
  },
  'team-page': async ({ page, size }) => {
    await size(1240, 960)
    await ownTeam(page)
  },
  'team-costs': async ({ page, size }) => {
    await size(1240, 1330)
    await withPrices(page)
    await ownTeam(page, withCosts)
    await page.waitForSelector('.day-chart svg')
  },
  'team-token': async ({ page, size, around, button }) => {
    await size(1240, 900)
    await withPrices(page)
    await ownTeam(page, withCosts)
    await button('Settings').click()
    await button('AI token').click()
    await page.getByRole('radio', { name: 'Team token' }).check()
    await page.locator('.ai-token select').selectOption('Example AI')
    await page.getByLabel('Token', { exact: true }).fill('made-up-token-for-the-picture')
    return around('.team-dialog[open]', 0)
  },
  'team-limits': async ({ page, size, around, button }) => {
    await size(1240, 800)
    await withPrices(page)
    await ownTeam(page, withCosts)
    await button('Settings').click()
    await button('Limits').click()
    return around('.team-dialog[open]', 0)
  },
  'team-bill': async ({ page, size, around }) => {
    await size(1240, 900)
    await withPrices(page)
    await ownTeam(page, withCosts)
    await page.getByRole('button', { name: /^View the bill/ }).first().click()
    await page.getByLabel('Objection').fill('The training took place for another team. Please remove it.')
    return around('.team-dialog[open]', 0)
  },
  'price-list': async ({ page, size, around }) => {
    await size(1240, 900)
    await withPrices(page)
    await ownTeam(page, withCosts)
    await page.getByRole('button', { name: 'Price list' }).click()
    return around('.price-dialog[open]', 0)
  },
  'ai-limit': async ({ page, size, around }) => {
    await size(1240, 800)
    await page.route('**/api/v1/ai', async (route) => route.fulfill({ json: { ...(await (await route.fetch()).json()), month: { currency: 'EUR', used: 48.7e6, limit: 50e6, left: 231.4e6, request: null } } }))
    await page.goto(`${WEB}/#/`)
    await page.locator('.account-button').click()
    await page.getByRole('button', { name: 'Request more' }).click()
    await page.getByLabel(/^Additional amount/).fill('50')
    await page.getByLabel('Reason').fill('Comparing the ABS faults of all winter drives.')
    return around('.ai-request[open]', 0)
  },
  'admin-costs': async ({ page, size }) => {
    await size(1240, 1180)
    await withPrices(page)
    await withBills(page)
    await page.goto(`${WEB}/#/admin/costs`)
    await page.waitForSelector('.asking li')
  },
  'admin-objection': async ({ page, size, around }) => {
    await size(1240, 900)
    await withPrices(page)
    await withBills(page)
    await page.goto(`${WEB}/#/admin/costs`)
    await page.getByRole('button', { name: 'Respond to Powertrain' }).click()
    await page.getByLabel('Response').fill('You are right. We have corrected the bill.')
    await page.getByLabel('Correction (optional)').fill('One person fewer')
    await page.getByLabel('Amount in EUR').fill('-25')
    return around('.team-dialog[open]', 0)
  },
  'admin-service': async ({ page, size, around, button }) => {
    await size(1240, 800)
    await withPrices(page)
    await withBills(page)
    await page.goto(`${WEB}/#/admin/costs`)
    await button('Add service or credit').click()
    await page.locator('.team-dialog[open] select').selectOption('t0')
    await page.getByLabel('Description').fill('Import of 300 recordings from your file server')
    await page.getByLabel('Amount in EUR').fill('90')
    await page.getByLabel('Feedback number (optional)').fill('48')
    return around('.team-dialog[open]', 0)
  },
  'admin-prices': async ({ page, size }) => {
    await size(1240, 780)
    await withPrices(page)
    await page.goto(`${WEB}/#/admin/prices`)
    await page.waitForSelector('.report-table')
  },
  'team-settings': async ({ page, size, around, button }) => {
    await size(1240, 800)
    await ownTeam(page, { changes: [{ what: 'cost_center', before: '4700', after: '4711', by: 'Lena Fischer', at: '2026-03-12T10:20:00' }] })
    await button('Settings').click()
    await button('Change history').click()
    return around('.team-dialog[open]', 0)
  },
  'team-proxy': async ({ page, size, around }) => {
    await size(1240, 800)
    await ownTeam(page)
    await page.getByRole('button', { name: /^Proxy for Ann Example/ }).click()
    return around('.team-dialog[open]', 0)
  },
  // Ann without a team, with a graph from before that has more signals than Ann can see.
  'signal-limit': async ({ page, size, open, inside, around }) => {
    await size(1240, 760)
    await open('vehicle', { lanes: [['VehicleSpeed'], ['LongAccel', 'LatAccel', 'YawRate'], ['WheelSpeedFL', 'WheelSpeedFR', 'WheelSpeedRL', 'WheelSpeedRR'], ['BrakePressure', 'BrakePedalPressure', 'SteeringWheelAngle', 'EngineSpeed']], p1: 64.9 })
    await page.route('**/teams/mine', async (route) => route.fulfill({ json: { ...(await (await route.fetch()).json()), role: 'visitor', team: null, request: null } }))
    await inside('features/workspace/store', ({ useWorkspace }, most) => useWorkspace.setState({ most }), 10)
    await page.waitForSelector('.locked')
    return around(['.explorer', '.graph'], 0)
  },
  notifications: async ({ page, size, around }) => {
    await size(1240, 800)
    await page.route('**/api/v1/notifications', (route) => route.fulfill({ json: notifications() }))
    await page.goto(`${WEB}/#/`)
    await page.locator('.bell .news-count').waitFor()
    await page.locator('.bell').click()
    return around(['.bell', '.notifications'], 14)
  },
  account: async (t) => {
    const page = await as(t, 'Carla Example', 620)
    await page.locator('.account-button').click()
    await page.locator('.account-used').waitFor()
    await page.locator('.account-mail').waitFor()
    return { page, ...(await t.aroundIn(page, ['.account-button', '.account'], 14)) }
  },
  about: async ({ page, files, size, dialog }) => {
    await size(1240, 700)
    await files('drives')
    await page.locator('.account-button').click()
    await page.getByRole('button', { name: 'About Meadas' }).click()
    await page.waitForSelector('.about-dialog[open]')
    return dialog()
  },
  'ai-token': async ({ page, size, around }) => {
    await size(1240, 860)
    await withoutToken(page)
    await page.route('**/api/v1/ai/usage?*', (route) => route.fulfill({ json: ownUsage() }))
    await page.goto(`${WEB}/#/`)
    await page.locator('.account-button').click()
    await page.getByRole('button', { name: 'Enter the AI token' }).click()
    await page.locator('.ai-token select').selectOption('Example AI')
    await page.getByLabel('Token', { exact: true }).fill('made-up-token-for-the-picture')
    await page.getByLabel('Model', { exact: true }).fill('example-model-new')
    return around('.ai-token-dialog', 0)
  },
  'ai-copilot': async ({ page, size, around }) => {
    await size(1240, 860)
    await withoutToken(page, [{ name: 'GitHub Copilot', host: 'GitHub', model: 'auto', takes_own: true, sign_in: true }])
    await page.goto(`${WEB}/#/`)
    await page.locator('.account-button').click()
    await page.getByRole('button', { name: 'Enter the AI token' }).click()
    await page.locator('.ai-token select').selectOption('GitHub Copilot')
    await page.getByRole('button', { name: 'Sign in with GitHub' }).hover()
    return around('.ai-token-dialog', 0)
  },
  'ai-token-needed': async (t) => {
    await t.size(1320, 800)
    await withoutToken(t.page)
    await t.open('vehicle', { lanes: ['WheelSpeedFL', 'BrakePressure'], view: [62, 72], bottom: 'assistant', list: false })
    await higher(t, 480)
    await t.button('New question').click()
    await t.page.fill('#assistant-question', QUESTION)
    await t.page.waitForSelector('.token-needed')
    return t.around('.bottom', 0)
  },
  'token-usage': async ({ page, size, around }) => {
    await size(1240, 860)
    await page.route('**/api/v1/ai/usage?*', (route) => route.fulfill({ json: ownUsage() }))
    await page.goto(`${WEB}/#/`)
    await page.locator('.account-button').click()
    await page.getByRole('button', { name: 'Show the token usage' }).click()
    await page.waitForSelector('.ai-usage .day-chart svg')
    return around('.ai-usage-dialog', 0)
  },
  'new-teams': async ({ page, size, around }) => {
    await size(1240, 620)
    await page.route('**/admin/report?*', (route) => route.fulfill({ json: report() }))
    await page.route('**/admin/team-requests', (route) => route.fulfill({ json: newTeams() }))
    await page.goto(`${WEB}/#/admin`)
    await page.getByRole('button', { name: 'Decline the request of Jonas Brandt' }).click()
    await page.getByLabel('Reason, for Jonas Brandt').fill('There is a team for this already. Ask Grace Lee to join Battery.')
    return around(['.appbar', '.asking'], 0)
  },

  // ------------------------------------------------------------------ administration
  report: async ({ page, size, settle }) => {
    await size(1240, 1000)
    await page.route('**/admin/report?*', (route) => route.fulfill({ json: report() }))
    await page.goto(`${WEB}/#/admin`)
    await page.waitForSelector('.tiles')
  },
  'server-state': async ({ page, size, around, settle }) => {
    await size(1240, 1000)
    await page.route('**/admin/report?*', (route) => route.fulfill({ json: report() }))
    await page.route('**/admin/server', (route) => route.fulfill({ json: serverState() }))
    await page.goto(`${WEB}/#/admin`)
    await page.getByRole('button', { name: 'Show all parts' }).click()
    await settle()
    return around('.server-state', 16)
  },
  'developer-page': async ({ page, size, settle }) => {
    await size(1240, 900)
    await page.goto(`${WEB}/#/developer`)
    await page.locator('.manual figure img').first().waitFor()
    await settle()
  },
  'others-workspaces': async ({ page, size, files, button }) => {
    await size(1240, 560)
    const others = report().workspaces.filter((w) => w.as_admin && w.databases)
    await page.route('**/admin/workspaces?*', (route) => {
      const text = new URL(route.request().url()).searchParams.get('q')
      return route.fulfill({ json: { workspaces: others.filter((w) => `${w.name} ${w.owner}`.toLowerCase().includes(text)), more: false } })
    })
    await files('drives')
    await button('Databases').click()
    await page.click('.library-button')
    await page.getByLabel('Search workspaces').fill('battery')
    await page.waitForSelector('.others li:only-child')
  },
  'report-times': async ({ page, size, around, settle }) => {
    await size(1240, 3600)
    await page.route('**/admin/report?*', (route) => route.fulfill({ json: report() }))
    await page.goto(`${WEB}/#/admin`)
    await page.waitForSelector('.times .day-chart svg')
    await settle()
    return around('.times', 16)
  },
  people: async ({ page, size, around, settle }) => {
    await size(1240, 5200)
    await page.route('**/admin/report?*', (route) => route.fulfill({ json: manyPeople() }))
    await page.goto(`${WEB}/#/admin`)
    await page.waitForSelector('.people-list')
    await page.getByLabel('Search people').fill('keller')
    await settle()
    return around('.people-list', 16)
  },
  'report-lists': async ({ page, size, around, settle }) => {
    await size(1240, 5200)
    await page.route('**/admin/report?*', (route) => route.fulfill({ json: report() }))
    await page.goto(`${WEB}/#/admin`)
    await page.waitForSelector('.tiles')
    await settle()
    return around([page.locator('h3', { hasText: /^Teams$/ }), page.locator('p', { hasText: 'People are in this list' })], 16)
  },
}
