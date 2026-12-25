/** Fills the empty tool with the sample recordings, two people and their workspaces. Everything in it is invented. */
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { API, PYTHON, ROOT, run, WEB } from './app.mjs'
import { settle, tools } from './stage.mjs'

const EXAMPLE = join(ROOT, 'docs', 'example')

export async function signIn(page, name) {
  await page.goto(WEB)
  await page.click('text=Sign in with Microsoft')
  await page.click(`text=Sign in as ${name}`)
  await page.waitForSelector('.files-head .space-button')
}

/** Asks the API as the person who is signed in. */
export async function ask(context, method, path, data) {
  const r = await context.request.fetch(API + path, { method, data, headers: { Origin: WEB } })
  if (!r.ok()) throw new Error(`${method} ${path}: ${r.status()} ${await r.text()}`)
  return r.status() === 204 ? null : r.json()
}

const wait = (ms) => new Promise((done) => setTimeout(done, ms))
async function until(check, what) {
  for (const end = Date.now() + 180_000; Date.now() < end; await wait(250)) {
    const found = await check()
    if (found) return found
  }
  throw new Error(`Waited too long for ${what}`)
}

/** Uploads a recording and waits until it can be opened. */
async function upload(context, space, file, name) {
  const content = readFileSync(file)
  const state = await ask(context, 'POST', '/measurements/uploads', { filename: name, size_bytes: content.length, fingerprint: null, allow_duplicate: true, workspace_id: space })
  for (let i = 0; i < state.total_chunks; i++) {
    const r = await context.request.put(`${API}/measurements/uploads/${state.id}/chunks/${i}`, { data: content.subarray(i * state.chunk_bytes, (i + 1) * state.chunk_bytes), headers: { Origin: WEB, 'Content-Type': 'application/octet-stream' } })
    if (!r.ok()) throw new Error(`${name}: ${await r.text()}`)
  }
  await ask(context, 'POST', `/measurements/uploads/${state.id}/complete`)
  await until(async () => {
    const m = await ask(context, 'GET', `/measurements/${state.id}`)
    if (m.status === 'FAILED') throw new Error(`${name}: ${m.error}`)
    return m.status === 'READY'
  }, name)
  return state.id
}

/** Attaches DBC and ARXML files, as far as the tool has not done it by itself. `files` are pairs of file and channel. */
async function attach(context, space, id, files) {
  const there = await ask(context, 'GET', `/measurements/${id}/databases`)
  for (const [file, channel, name] of files) {
    if (there.some((x) => x.can_channel === channel)) continue
    const library = await ask(context, 'GET', `/databases?workspace=${space}`)
    const known = library.find((x) => x.filename === name)
    const r = known ?? await context.request.post(`${API}/databases?workspace=${space}`, { multipart: { file: { name, mimeType: 'application/octet-stream', buffer: typeof file === 'string' ? readFileSync(file) : file } }, headers: { Origin: WEB } }).then((x) => x.json())
    await ask(context, 'POST', `/measurements/${id}/databases`, { database_id: r.id, can_channel: channel })
  }
  await until(async () => (await ask(context, 'GET', `/measurements/${id}/channels`)).length > 0, `the signals of ${id}`)
}

/** The same car from another maker: only the names are different. */
function otherNames() {
  const names = {
    VehicleSpeed: 'v_Fzg_angez', YawRate: 'PsiPunkt', SteeringWheelAngle: 'LRW_Winkel', BrakePressed: 'Bremse_betaetigt', GearPosition: 'Fahrstufe_ist', LongAccel: 'ax_Fzg', LatAccel: 'ay_Fzg',
    BrakePressure: 'pBremse', BrakePedalPressure: 'pPedal', SteeringWheelSpeed: 'LRW_Geschw', VehicleStatus: 'FZ_Status', VehicleDynamics: 'FZ_Dynamik', SteeringSensor: 'LRW_1',
    WheelSpeedFL: 'nRad_VL', WheelSpeedFR: 'nRad_VR', WheelSpeedRL: 'nRad_HL', WheelSpeedRR: 'nRad_HR', WheelSpeeds: 'ESP_Rad',
  }
  let text = readFileSync(join(EXAMPLE, 'vehicle.dbc'), 'latin1')
  for (const [from, to] of Object.entries(names)) text = text.replace(new RegExp(`\\b${from}\\b`, 'g'), to)
  return Buffer.from(text, 'latin1')
}

export async function setup(folder, ann, bob, page) {
  const samples = join(folder, 'samples')
  // They take a while, so the drives are uploaded in the meantime.
  const written = run(PYTHON, ['-m', 'app.samples', samples], { cwd: join(ROOT, 'backend'), stdio: 'ignore' })
  written.catch(() => {}) // reported below
  const ids = {}
  const space = async (context, name) => (await ask(context, 'POST', '/workspaces', { name })).id

  const drives = await space(ann, 'Test drives')
  const engine = await space(ann, 'Engine tests')
  const network = await space(ann, 'Networks')
  const other = await space(ann, 'Other car')
  const fresh = await space(ann, 'New logs') // no file here can be attached by itself
  await ask(ann, 'PUT', `/workspaces/${drives}/members`, { username: 'bob@example.com', can_edit: true })
  await ask(ann, 'PUT', `/checks?workspace=${drives}`, {
    name: 'Hard braking', match: 'all', min_duration_ns: 200_000_000, computed: [],
    conditions: [{ signal: { name: 'LongAccel', group: 'VehicleDynamics', source: 'CAN 1' }, operator: '<', value: -4 }],
  })
  await ask(ann, 'PUT', `/checks?workspace=${engine}`, {
    name: 'Overspeed', match: 'all', min_duration_ns: 500_000_000, computed: [],
    conditions: [{ signal: { name: 'VehicleSpeed', group: 'VehicleMotion', source: 'CAN 1' }, operator: '>', value: 95 }],
  })

  const car = [[join(EXAMPLE, 'vehicle.dbc'), 1, 'vehicle.dbc']]
  const buses = [[join(samples, 'sample.dbc'), 1, 'sample.dbc'], [join(samples, 'sample_j1939.dbc'), 2, 'sample_j1939.dbc']]
  const arxml = (channel) => [join(samples, 'sample_network.arxml'), channel, 'sample_network.arxml']
  for (const name of ['vehicle', 'parking', 'roadworks', 'country_road', 'city', 'motorway']) {
    ids[name] = await upload(ann, drives, join(EXAMPLE, `${name}.blf`), `${name}.blf`)
    await attach(ann, drives, ids[name], car)
  }
  ids.other = await upload(ann, other, join(EXAMPLE, 'motorway.blf'), 'other_car.blf')
  await attach(ann, other, ids.other, [[otherNames(), 1, 'other_car.dbc']])
  await written
  ids.log = await upload(ann, engine, join(samples, 'sample.blf'), 'sample.blf')
  await attach(ann, engine, ids.log, buses)
  ids.mf4 = await upload(ann, engine, join(samples, 'sample.mf4'), 'sample.mf4')
  ids.network = await upload(ann, network, join(samples, 'sample_network.blf'), 'sample_network.blf')
  await attach(ann, network, ids.network, [arxml(1001), arxml(2001), arxml(4001)]) // LIN 1, FlexRay 1, Ethernet PDU 1
  ids.container = await upload(ann, network, join(samples, 'sample_container.blf'), 'sample_container.blf')
  await attach(ann, network, ids.container, [arxml(1)])
  ids.nameless = await upload(ann, fresh, join(samples, 'sample.blf'), 'without_dbc.blf')
  await ask(ann, 'DELETE', `/measurements/${await upload(ann, network, join(samples, 'sample.asc'), 'wrong_file.asc')}`)

  const winter = await space(bob, 'Winter drives')
  await upload(bob, winter, join(EXAMPLE, 'country_road.blf'), 'snow_day_1.blf')
  await ask(bob, 'PUT', `/workspaces/${winter}/members`, { username: 'ann@example.com', can_edit: false })
  const spaces = { drives, engine, network, other, winter, fresh }
  spaces.winter2 = await space(ann, 'Cold starts')
  await prepare(ann, page, ids, spaces)
  const known = { ids, spaces }
  writeFileSync(join(folder, 'setup.json'), JSON.stringify(known))
  return known
}

/** What people have made in their recordings: which signals the vehicle view uses, a computed signal, displays and comments. */
async function prepare(ann, page, ids, spaces) {
  // As a person does it: load the mapping file, and keep it.
  const { open } = tools(page, { ids, spaces })
  await open('vehicle', { lanes: ['VehicleSpeed'], bottom: 'vehicle' })
  const signals = page.getByRole('button', { name: 'Signals', exact: true }).last()
  if (await signals.getAttribute('aria-pressed') === 'false') await signals.click()
  const chosen = page.waitForEvent('filechooser')
  await page.getByRole('button', { name: 'Load mapping' }).click()
  await (await chosen).setFiles(join(ROOT, 'docs', 'vehicle_mapping_example.csv'))
  await page.getByRole('button', { name: 'Keep these signals' }).click()
  await settle(page)

  const signal = async (id, name) => (await ask(ann, 'GET', `/measurements/${id}/channels`)).flatMap((g) => g.signals).find((x) => x.name === name).id
  await ask(ann, 'POST', `/measurements/${ids.mf4}/computed`, {
    name: 'EnginePower', unit: 'kW', formula: 'EngineSpeed * EngineTorque * 2 * pi / 60000',
    inputs: { EngineSpeed: await signal(ids.mf4, 'EngineSpeed'), EngineTorque: await signal(ids.mf4, 'EngineTorque') },
  })
  for (const [start, end, text] of [[60, 60, 'Pedestrian steps onto the road'], [65.2, 68.4, 'Hard stop: EBA helps the driver'], [67.1, 67.1, 'ABS: front left wheel locks']]) {
    await ask(ann, 'POST', `/measurements/${ids.vehicle}/bookmarks`, { start_ns: Math.round(start * 1e9), end_ns: Math.round(end * 1e9), text })
  }
  for (const [name, lanes] of [['Braking', ['VehicleSpeed', 'BrakePressure', 'LongAccel']], ['Steering', ['SteeringWheelAngle', 'YawRate']], ['Wheels', [['WheelSpeedFL', 'WheelSpeedFR', 'WheelSpeedRL', 'WheelSpeedRR']]]]) {
    await open('vehicle', { lanes })
    const content = await page.evaluate(async (id) => {
      const { capture } = await import('/src/features/workspace/display.ts')
      const { useWorkspace } = await import('/src/features/workspace/store.ts')
      const { queryClient } = await import('/src/api/queryClient.ts')
      return capture(useWorkspace.getState(), queryClient.getQueryData(['channels', id]))
    }, ids.vehicle)
    const saved = await ask(ann, 'PUT', `/displays?workspace=${spaces.drives}`, { name, content })
    if (name === 'Braking') await ask(ann, 'PUT', `/displays/${saved.id}/standard`, { standard: true })
  }
}
