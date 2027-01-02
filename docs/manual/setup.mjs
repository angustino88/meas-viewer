/** Fills the empty tool with the sample recordings, two members and their workspaces. Everything in it is invented. */
import { readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join, relative } from 'node:path'
import { API, PYTHON, ROOT, run, WEB } from './app.mjs'
import { settle, tools } from './stage.mjs'

const EXAMPLE = join(ROOT, 'docs', 'example')
/** Each sign-in needs it again, but the stand-in for Jira takes every token. */
export const JIRA_TOKEN = 'made-up-token-for-the-pictures-4711'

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
/** The server works on a question by itself. */
const answered = (context, path) => until(async () => (await ask(context, 'GET', path)).state !== 'running', 'the answer')

/** Uploads a recording and waits until it can be opened. A video is gone then, because it belongs to its recording. */
async function upload(context, space, file, name, video = false) {
  const content = readFileSync(file)
  const state = await ask(context, 'POST', '/measurements/uploads', { filename: name, size_bytes: content.length, fingerprint: null, allow_duplicate: true, workspace_id: space })
  for (let i = 0; i < state.total_chunks; i++) {
    const r = await context.request.put(`${API}/measurements/uploads/${state.id}/chunks/${i}`, { data: content.subarray(i * state.chunk_bytes, (i + 1) * state.chunk_bytes), headers: { Origin: WEB, 'Content-Type': 'application/octet-stream' } })
    if (!r.ok()) throw new Error(`${name}: ${await r.text()}`)
  }
  await ask(context, 'POST', `/measurements/uploads/${state.id}/complete`)
  await until(async () => {
    const m = (await ask(context, 'GET', '/measurements')).find((x) => x.id === state.id)
    if (!m) return video
    if (m.status === 'FAILED') throw new Error(`${name}: ${m.error}`)
    return m.status === 'READY'
  }, name)
  return state.id
}

/** Puts a DBC or ARXML file into the library of a workspace. */
async function addDatabase(context, space, name, buffer) {
  const r = await context.request.post(`${API}/databases?workspace=${space}`, { multipart: { file: { name, mimeType: 'application/octet-stream', buffer } }, headers: { Origin: WEB } })
  if (!r.ok()) throw new Error(`${name}: ${await r.text()}`)
  return r.json()
}

/** Attaches DBC and ARXML files, as far as the tool has not done it by itself. `files` are pairs of file and channel. */
async function attach(context, space, id, files) {
  const there = await ask(context, 'GET', `/measurements/${id}/databases`)
  for (const [file, channel, name] of files) {
    if (there.some((x) => x.can_channel === channel)) continue
    const library = await ask(context, 'GET', `/databases?workspace=${space}`)
    const known = library.find((x) => x.filename === name)
    const r = known ?? await addDatabase(context, space, name, typeof file === 'string' ? readFileSync(file) : file)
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

/** A later version of the DBC file, to compare both. */
function nextVersion() {
  const changes = [
    ['BrakePressure : 32|12@1+ (0.1,0) [0|250]', 'BrakePressure : 32|12@1+ (0.05,0) [0|204]'],
    ['SG_ BrakePedalPressure', 'SG_ PedalPressure'],
    ['0 "N" 1 "D" 14 "R" 15 "P"', '0 "N" 1 "D" 2 "B" 14 "R" 15 "P"'],
    ['"bar" GPS\n\nBO_ 424', '"bar" GPS\n SG_ EpbActive : 60|1@1+ (1,0) [0|1] "" GPS\n\nBO_ 424'],
    ['BO_ 424 SteeringSensor', 'BO_ 425 SteeringSensor'],
    ['YawRate : 0|16@1- (0.01,0) [-200|200]', 'YawRate : 0|16@1- (0.01,0) [-163|163]'],
    ['BO_ 448 GPS_Position', 'BO_ 496 TirePressure: 4 ESP\n SG_ TirePressureFL : 0|8@1+ (0.02,0) [0|5] "bar" GPS\n SG_ TirePressureFR : 8|8@1+ (0.02,0) [0|5] "bar" GPS\n\nBO_ 448 GPS_Position'],
    [/BO_ 1315 Lane_NextRight.*?\n\n/s, ''],
    [/\bLongAccel\b/g, 'AccelLongitudinal'], // a display and a check use it
    [/\bGPS\b(?!_)/g, 'GNSS'], // a node with a new name, which nearly every message has
  ]
  let text = readFileSync(join(EXAMPLE, 'vehicle.dbc'), 'latin1').replaceAll('\r', '')
  for (const [from, to] of changes) {
    const before = text
    text = text.replace(from, to)
    if (text === before) throw new Error(`vehicle.dbc does not have ${from} any more`)
  }
  return Buffer.from(text, 'latin1')
}

/** A later version of the ARXML file: some names are new. */
function nextNetwork(file) {
  let text = readFileSync(file, 'utf8')
  for (const [from, to] of [['MotorPdu', 'EnginePdu'], ['WindowState', 'WindowStatus'], ['<SHORT-NAME>Doors<', '<SHORT-NAME>Body<']]) {
    if (!text.includes(from)) throw new Error(`sample_network.arxml does not have ${from} any more`)
    text = text.replaceAll(from, to)
  }
  return Buffer.from(text)
}

export async function setup(folder, ann, bob, page) {
  const samples = join(folder, 'samples')
  // They take a while, so the drives are uploaded in the meantime.
  const written = run(PYTHON, ['-m', 'app.samples', samples], { cwd: join(ROOT, 'backend'), stdio: 'ignore' })
  written.catch(() => {}) // reported below
  const ids = {}
  const space = async (context, name) => (await ask(context, 'POST', '/workspaces', { name, team_access: 'edit' })).id

  // Ann is an administrator, so the team is there at once. Bob has another one, which Ann confirms.
  await ask(ann, 'POST', '/teams/requests/new', { name: 'Vehicle dynamics', about: 'Brakes, steering and driver assistance', cost_center: '4711' })
  await ask(bob, 'POST', '/teams/requests/new', { name: 'Powertrain', about: 'Engines and gearboxes', cost_center: '4802' })
  const [asked] = await ask(ann, 'GET', '/admin/team-requests')
  await ask(ann, 'PUT', `/admin/team-requests/${asked.id}`, { approve: true })
  await ask(bob, 'PUT', '/teams/requests/seen', {})
  // Without this, each person of a team would need a personal token.
  for (const x of [ann, bob]) await ask(x, 'PUT', `/teams/${(await ask(x, 'GET', '/teams/mine')).team.id}/ai`, { way: 'server' })
  const withBob = (id) => ask(ann, 'PUT', `/workspaces/${id}/members`, { username: 'bob@example.com', can_edit: true })
  const drives = await space(ann, 'Test drives')
  const engine = await space(ann, 'Engine tests')
  const network = await space(ann, 'Networks')
  const other = await space(ann, 'Other car')
  const fresh = await space(ann, 'New logs') // no file here can be attached by itself
  await withBob(drives)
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
  await addDatabase(ann, drives, 'vehicle_v2.dbc', nextVersion())
  // Only some of the recordings, because others are ticked in the list by the scenes.
  for (const [name, color, tags, recordings] of [['Brake tests', 'red', ['ABS', 'dry road'], ['vehicle']], ['Parking', 'blue', ['town'], ['parking']], ['Night drives', 'purple', ['motorway', 'dry road'], ['roadworks']]]) {
    const folder = await ask(ann, 'POST', `/folders?workspace=${drives}`, { name, color, tags })
    for (const x of recordings) await ask(ann, 'PATCH', `/measurements/${ids[x]}`, { folder_id: folder.id })
  }
  // For the session about a comparison alone, so that nobody is seen working in the other pictures.
  const supplier = await space(ann, 'Supplier files')
  await withBob(supplier)
  await addDatabase(ann, supplier, 'vehicle.dbc', readFileSync(join(EXAMPLE, 'vehicle.dbc')))
  await addDatabase(ann, supplier, 'vehicle_v2.dbc', nextVersion())
  ids.other = await upload(ann, other, join(EXAMPLE, 'motorway.blf'), 'other_car.blf')
  // The first version does not know one message yet, so that the second one is suggested instead of it.
  const names = otherNames()
  await attach(ann, other, ids.other, [[Buffer.from(names.toString('latin1').replace(/BO_ 1315 Lane_NextRight[^]*?\r?\n\r?\n/, ''), 'latin1'), 1, 'other_car.dbc']])
  await addDatabase(ann, other, 'other_car_v2.dbc', names)
  await written
  await run(PYTHON, [join(import.meta.dirname, 'checksums.py'), samples])
  // Signals and frames in one file
  ids.logger = await upload(ann, other, join(samples, 'sample_logger.mf4'), 'logger.mf4')
  await attach(ann, other, ids.logger, [[join(samples, 'sample.dbc'), 1, 'sample.dbc']])
  ids.checksums = await upload(ann, other, join(samples, 'checksums.blf'), 'body.blf')
  await attach(ann, other, ids.checksums, [[join(samples, 'checksums.dbc'), 1, 'body.dbc']])
  await upload(ann, drives, join(EXAMPLE, 'vehicle.avi'), 'vehicle.avi', true)
  ids.log = await upload(ann, engine, join(samples, 'sample.blf'), 'sample.blf')
  await attach(ann, engine, ids.log, buses)
  ids.mf4 = await upload(ann, engine, join(samples, 'sample.mf4'), 'sample.mf4')
  ids.network = await upload(ann, network, join(samples, 'sample_network.blf'), 'sample_network.blf')
  await attach(ann, network, ids.network, [arxml(1001), arxml(2001), arxml(4001)]) // LIN 1, FlexRay 1, Ethernet PDU 1
  ids.container = await upload(ann, network, join(samples, 'sample_container.blf'), 'sample_container.blf')
  await attach(ann, network, ids.container, [arxml(1)])
  await addDatabase(ann, network, 'sample_network_v2.arxml', nextNetwork(join(samples, 'sample_network.arxml')))
  ids.diagnostics = await upload(ann, fresh, join(samples, 'diagnostics.blf'), 'diagnostics.blf')
  const describe = async (id, name, workspace = fresh, from = samples) => {
    const file = await ann.request.post(`${API}/names?workspace=${workspace}`, { multipart: { file: { name, mimeType: 'application/octet-stream', buffer: readFileSync(join(from, name)) } }, headers: { Origin: WEB } })
    if (!file.ok()) throw new Error(await file.text())
    const names = (await file.json()).id
    await ask(ann, 'PUT', `/measurements/${id}/names/${names}`)
    return names
  }
  await describe(ids.diagnostics, 'diagnostics_names.csv')
  // The same with a description of the ECUs. It is uploaded later, so that it does not get used for the one before.
  ids.described = await upload(ann, fresh, join(samples, 'diagnostics.blf'), 'workshop.blf')
  const vehicle = await describe(ids.described, 'diagnostics_vehicle.pdx')
  await describe(ids.described, 'diagnostics_gateway.cdd')
  await ask(ann, 'PUT', `/measurements/${ids.described}/names/${vehicle}/choice`, { ecu: 0x7e8, layer: 'Engine_petrol' })
  ids.ethernet = await upload(ann, network, join(samples, 'diagnostics_ethernet.blf'), 'ethernet.blf')
  await describe(ids.ethernet, 'diagnostics_ethernet_names.csv', network)
  // Both fit this log, and are suggested. A third one is for another car.
  for (const x of ['sample.dbc', 'sample_j1939.dbc']) await addDatabase(ann, fresh, x, readFileSync(join(samples, x)))
  await addDatabase(ann, fresh, 'vehicle.dbc', readFileSync(join(EXAMPLE, 'vehicle.dbc')))
  ids.nameless = await upload(ann, fresh, join(samples, 'sample.blf'), 'without_dbc.blf')
  await ask(ann, 'DELETE', `/measurements/${await upload(ann, network, join(samples, 'sample.asc'), 'wrong_file.asc')}`)

  const winter = await space(bob, 'Winter drives')
  await upload(bob, winter, join(EXAMPLE, 'country_road.blf'), 'snow_day_1.blf')
  await ask(bob, 'PUT', `/workspaces/${winter}/members`, { username: 'ann@example.com', can_edit: false })
  for (const x of [ann, bob]) await ask(x, 'PUT', '/notifications/read', {}) // else the bell has a number in each picture
  const spaces = { drives, engine, network, other, winter, fresh, supplier }
  spaces.winter2 = await space(ann, 'Cold starts')
  const { asking, conflicts } = await prepare(ann, page, ids, spaces)
  // Requirements of a project. No other picture opens this workspace, so the answers of the other drives stay as they are.
  ids.required = await upload(ann, supplier, join(EXAMPLE, 'vehicle.blf'), 'brake_test_4.blf')
  await attach(ann, supplier, ids.required, [[join(EXAMPLE, 'vehicle.dbc'), 1, 'vehicle.dbc']])
  // A DID with a layout of bits, and the CSV file that describes it
  await run(PYTHON, [join(import.meta.dirname, 'layout.py'), samples])
  ids.layout = await upload(ann, supplier, join(samples, 'layout.blf'), 'engine_values.blf')
  await describe(ids.layout, 'diagnostics_layout.csv', supplier, EXAMPLE)
  const older = await document(ann, supplier, 'Brake requirements.csv', REQUIREMENTS.replace('0.3 s', '0.5 s').replace(/BRK-21.*\n/, ''), 'Model A')
  await until(async () => (await ask(ann, 'GET', `/knowledge/${older}`)).state === 'ready', 'the older requirements')
  const newer = await document(ann, supplier, 'Brake requirements.csv', REQUIREMENTS, 'Model A')
  await until(async () => (await ask(ann, 'GET', `/knowledge/${newer}`)).state === 'ready', 'the requirements')
  const theirs = await document(ann, supplier, 'Sensor requirements.csv', SUPPLIER_REQUIREMENTS, 'Model A')
  const tickets = await document(ann, supplier, 'Jira tickets 2026.csv', TICKETS, 'Model A')
  await until(async () => (await ask(ann, 'GET', `/knowledge/${theirs}`)).state === 'ready', 'the requirements of the supplier')
  await until(async () => (await ask(ann, 'GET', `/knowledge/${tickets}`)).state === 'ready', 'the tickets')
  const about = `/measurements/${ids.required}/ai/analyses`
  const { id: requirements } = await ask(ann, 'POST', about, { question: REQUIRED_QUESTION })
  await answered(ann, `${about}/${requirements}`)
  // One of the samples that everybody has
  const sample = async () => (await ask(ann, 'GET', '/measurements')).find((m) => m.workspace_id === 'e'.repeat(32) && m.filename === 'country_road.blf')
  await until(async () => (await sample())?.status === 'READY', 'the examples')
  ids.sample = (await sample()).id
  // The bus and the inside of a control unit, for the questions about both
  const all = (await ask(ann, 'GET', '/measurements')).filter((m) => m.workspace_id === 'e'.repeat(32))
  for (const [key, name] of [['bus', 'city.blf'], ['inside', 'city.mf4']]) ids[key] = all.find((m) => m.filename === name).id
  await until(async () => (await Promise.all([ids.bus, ids.inside].map((id) => ask(ann, 'GET', `/measurements/${id}`)))).every((m) => m.status === 'READY'), 'the two files')
  const a = await ask(ann, 'POST', `/measurements/${ids.bus}/ai/analyses`, { question: FILES_QUESTION, beside: [{ id: ids.inside, letter: 'B', offset_ns: -3_250_000_000 }] })
  await answered(ann, `/measurements/${ids.bus}/ai/analyses/${a.id}`)
  const known = { ids, spaces, asking, conflicts }
  writeFileSync(join(folder, 'setup.json'), JSON.stringify(known))
  return known
}

export const QUESTION = 'Why does the front left wheel lock when the car stops?'
export const TEST_QUESTION = 'Why does the ACC report a fault at 60 s?'
export const CODE_QUESTION = 'The camera works. Why does the FCW report a fault from 60 s on?'
export const UNCLEAR_QUESTION = 'Why did the driver assistance not work?'
export const RULE_QUESTION = 'Does the FCW ever report a fault when it should still work?'
export const PLACE_QUESTION = 'The FCW warns at 53.7 s, but nothing is ahead. Which place in the software has set it?'
export const FILES_QUESTION = 'Do both files match, and what explains any difference?'
export const REQUIRED_QUESTION = 'Does this drive meet BRK-12, BRK-14, BRK-17 and BRK-21?'
export const SOFTWARE = join(EXAMPLE, 'software', 'driver-assistance')
/** What the assistant can look up, see ai.mjs. */
const SPECIFICATION = `# Brake test

## Procedure
Drive at 50 km/h on a dry road, and press the brake pedal as hard as possible until the car stands. Repeat it three times.

## Slip of the wheels
A wheel may lose more than 30 % of its speed for 0.3 s at most. Then the ABS must let some of the pressure out. All four wheels are measured with WheelSpeedFL, WheelSpeedFR, WheelSpeedRL and WheelSpeedRR.

## Temperature
Wait until the brakes are colder than 100 °C before the next stop.
`

/** As a tool for requirements exports them */
const REQUIREMENTS = `ID;Title;Description;Status
BRK-12;Brake light;The brake light shall be on 0.3 s after the driver has pressed the brake pedal at the latest.;Approved
BRK-14;No locked front wheel;While the vehicle drives faster than 15 km/h, no front wheel shall turn slower than 10 km/h.;Approved
BRK-17;Temperature;The brake discs shall never be hotter than 550 °C.;Approved
BRK-19;Pedal travel;The driver shall not press the pedal further than 60 mm.;Rejected
BRK-21;Emergency stop;When the vehicle brakes with more than 7 m/s² from above 60 km/h, the hazard lights shall be on after 0.5 s at the latest.;In review
`

/** As Jira exports them. The names are invented, and Meadas takes them out */
const TICKETS = `Summary,Issue key,Issue id,Issue Type,Status,Resolution,Assignee,Reporter,Created,Component/s,Description,Custom field (Root Cause),Comment,Comment
Radar reports blindness after a cold start,VEH-101,20001,Bug,Closed,Fixed,Max Example,Eva Sample,05/Jan/26 9:12 AM,Radar,"FrntRdr_Blind is 1 for about 40 s after the start, but only below -10 °C. Eva Sample has seen it in three vehicles.",The heater of the radome was off because the outside temperature was not known yet,05/Jan/26 9:12 AM;max;Could be ice on the radome.,09/Jan/26 2:40 PM;eva;Software 3.4 heats when the temperature is not known. Tested at -15 °C: no fault any more. The change: https://bitbucket.example.com/projects/ADAS/repos/front-radar/pull-requests/212 and the analysis: https://wiki.example.com/display/ADAS/Blind+radar
Front radar blind in the frost,VEH-107,20007,Bug,Closed,Fixed,Max Example,Eva Sample,08/Jan/26 7:20 AM,Radar,"FrntRdr_Blind is 1 after a cold start in the frost, so the ACC is not available for the first minute.",,,
ABS lamp comes on while parking,VEH-114,20014,Bug,Closed,Fixed,Max Example,Eva Sample,12/Jan/26 8:05 AM,Brakes,The ABS lamp lights up at walking pace with full steering lock. Trouble code C0035.,The gap of the wheel speed sensor at the front left was too large,14/Jan/26 11:20 AM;max;WheelSpeedFL drops to 0 for 200 ms each time.,
Display restarts while driving,VEH-120,20020,Bug,Open,,Max Example,Eva Sample,20/Jan/26 7:30 AM,Display,The display goes dark for 3 s and starts again. It was seen twice on the motorway.,,,
`

/** The same with a status that Meadas cannot know */
const SUPPLIER_REQUIREMENTS = `ID;Description;Priority;Supplier Status
${['Agreed', 'Agreed', 'Not agreed', 'Agreed', '30', 'Partly agreed', 'Agreed', '30', 'Agreed', ''].map((x, i) => `SEN-${i + 1};The sensor shall send its message every ${10 * (i + 1)} ms.;${i % 3 ? 'High' : 'Low'};${x}`).join('\n')}
`

/** How this team works, which the assistant follows. The second one is not finished. */
const TEAM_SKILL = {
  kind: 'skill', title: 'Find out who brakes the car', area: 'recording',
  when: 'The car brakes, and the question is whether the driver, the ACC or the AEB wants it, or what belongs to the braking.',
  needs: 'LongAccel, BrakePedalPressure, BrakePressure and ACC_AccelRequest. Without BrakePedalPressure, nobody can rule out the driver.',
  steps: '1. **Find signals** for the acceleration and the brakes.\n2. **What goes with it** while LongAccel is below -1 m/s²: which signal begins to change before the car slows down?\n3. **Usual values** of LongAccel and BrakePressure: does the car brake harder than on our other drives?',
  decide: '- BrakePedalPressure rises first: the driver brakes.\n- ACC_AccelRequest falls first, and the pedal stays at 0 bar: the ACC brakes.\n- AEB_DecelRequest falls first: the AEB brakes. Then look for the object ahead.',
  avoid: 'With the EBA, the car brakes harder than the pedal asks for. That is no fault.',
}
const DRAFT_SKILL = {
  kind: 'skill', title: 'Compare a hard stop with the specification', area: 'recording', draft: true, tags: ['Model A'],
  when: 'A brake test has to be compared with the brake test specification.',
  steps: '1. **Search the knowledge** for the limits of the slip.\n2. **Search events** where a wheel loses more speed than the limit allows.',
}

/** Imports the invented software of a control unit, as the browser does it. Returns its ID. */
async function software(ann, space, from, version) {
  const { id } = await ask(ann, 'POST', `/code?workspace=${space}`, { project: 'Driver assistance', version })
  const body = new FormData()
  for (const x of readdirSync(from, { recursive: true, withFileTypes: true })) {
    if (x.isFile()) body.append('files', new File([readFileSync(join(x.parentPath, x.name))], relative(from, join(x.parentPath, x.name)).replaceAll('\\', '/')))
  }
  const r = await ann.request.post(`${API}/code/${id}/files`, { multipart: body, headers: { Origin: WEB } })
  if (!r.ok()) throw new Error(await r.text())
  await ask(ann, 'POST', `/code/${id}/finish`)
  return id
}

/** Adds a document to the knowledge of a workspace. Returns its ID. */
async function document(ann, space, name, text, ...tags) {
  const body = new FormData()
  body.append('file', new File([text], name))
  for (const x of tags) body.append('tag', x)
  const r = await ann.request.post(`${API}/knowledge/documents?workspace=${space}`, { multipart: body, headers: { Origin: WEB } })
  if (!r.ok()) throw new Error(await r.text())
  return (await r.json()).id
}

/** What people have made in their recordings: which signals the vehicle view uses, a computed signal, displays and comments. */
async function prepare(ann, page, ids, spaces) {
  const know = `?workspace=${spaces.drives}`
  const old = await document(ann, spaces.drives, 'Brake test specification 2025.md', SPECIFICATION.replace('30 %', '40 %'), 'Model A', 'Release 3')
  const now = await document(ann, spaces.drives, 'Brake test specification.md', SPECIFICATION, 'Model A', 'Release 4')
  await ask(ann, 'POST', `/knowledge/marks${know}`, { ids: [old], outdated: true })
  while ((await ask(ann, 'GET', `/knowledge/summary${know}`)).waiting) await wait(200)
  await ask(ann, 'PUT', `/knowledge/${now}/about`, { title: 'Brake test specification', tags: ['Model A', 'Release 4'], start_here: true })
  const solved = {
    kind: 'case', title: 'One front wheel locks before the other', symptom: 'In a hard stop only one front wheel locks, and the ABS works several times.',
    cause: 'The tire of this wheel was worn, so it had less grip.', proof: 'With the front wheels swapped, the right wheel locked first. The tread was 2.1 mm on this tire and 5.8 mm on the other one.',
    not_it: 'The brake: both front wheels got the same pressure.', lesson: 'When only one wheel locks, measure the tread of both tires before you look at the brakes.', fix: 'New tires on both sides of the axle.', measurement_id: ids.roadworks, tags: ['Model A'],
    pattern: { match: 'all', min_duration_ns: 0, computed: [], conditions: [['WheelSpeedFL', '<', 10], ['WheelSpeedFR', '>', 12]].map(([name, operator, value]) => ({ signal: { name, group: 'WheelSpeeds', source: 'CAN 1' }, operator, value })) },
  }
  const { id: solvedId } = await ask(ann, 'POST', `/knowledge${know}`, solved)
  await ask(ann, 'POST', `/knowledge${know}`, { kind: 'term', title: 'ABS and EBA', text: 'ABS: anti-lock braking system. It lets some of the pressure out when a wheel locks.\nEBA: emergency brake assist. It brakes harder when the driver is fast, but too weak.', start_here: true })
  await ask(ann, 'POST', `/knowledge${know}`, { kind: 'rule', title: 'Supply voltage', text: 'BatteryVoltage must stay between 11.5 V and 15 V while the engine runs.' })
  for (const x of [TEAM_SKILL, DRAFT_SKILL]) await ask(ann, 'POST', `/knowledge${know}`, x)
  // What the Knowledge Center shows. Nothing is there before somebody has shared it.
  for (const x of (await ask(ann, 'GET', `/knowledge${know}`)).filter((x) => ['case', 'rule', 'term'].includes(x.kind))) await ask(ann, 'PUT', `/hub/${x.id}/sharing${know}`, { mode: 'auto' })
  // One of another workspace waits, because of what is in its text.
  await ask(ann, 'POST', `/knowledge?workspace=${spaces.supplier}`, { kind: 'rule', title: 'Wake-up of the gateway', text: 'The gateway must forward the first frame at most 300 ms after the bus wakes up. Seen on WVWZZZ1JZ3W386752.\nQuestions: carla@supplier.example', tags: ['component=Gateway'], sharing: 'auto' })
  // Nobody has chosen a domain, so the AI does it.
  await until(async () => (await ask(ann, 'GET', `/knowledge/summary${know}`)).unsorted === 0, 'the domains')
  // Two recordings that are deleted below. Their answers stay.
  const lost = [await upload(ann, spaces.drives, join(EXAMPLE, 'vehicle.blf'), 'brake_test_3.blf'), await upload(ann, spaces.drives, join(EXAMPLE, 'motorway.blf'), 'old_wheels.blf')]
  for (const id of lost) await attach(ann, spaces.drives, id, [[join(EXAMPLE, 'vehicle.dbc'), 1, 'vehicle.dbc']])
  // The drives were checked before there was this case, so once more.
  await ask(ann, 'POST', `/checks/run${know}`)
  await until(async () => (await ask(ann, 'GET', `/measurements${know}`)).filter((m) => m.workspace_id === spaces.drives).every((m) => m.checks?.state === 'DONE'), 'the checks')
  // Two questions that the knowledge could not answer. In one of them, a person knew that the cause was wrong.
  const asked = async (question, recording = ids.motorway, more = {}) => {
    const all = `/measurements/${recording}/ai/analyses`
    const a = await ask(ann, 'POST', all, { question, ...more })
    await answered(ann, `${all}/${a.id}`)
    return `${all}/${a.id}`
  }
  await asked('Why does the steering wheel vibrate on a rough road?')
  const wrong = await asked('Why does the steering wheel vibrate at 120 km/h?')
  await ask(ann, 'PUT', `${wrong}/causes/0`, { ruled_out: true, note: 'The wheels were balanced the day before' })
  await asked('What else is different whenever the car brakes?')
  await asked(QUESTION, ids.vehicle)
  await software(ann, spaces.drives, `${SOFTWARE}-2.3`, '2.3')
  const code = await software(ann, spaces.drives, SOFTWARE, '2.4.1')
  await ask(ann, 'PUT', `/code/${code}/shares/${spaces.winter2}`)
  // One click has made a case of the first one, and the AI has written its text.
  const solvedByCode = (await asked(RULE_QUESTION, ids.country_road, { code })).split('/').at(-1)
  const { id: clicked, title: atFirst } = await ask(ann, 'POST', `/knowledge/answers/${solvedByCode}/confirm${know}`, { cause_number: 0, said: '' })
  await until(async () => (await ask(ann, 'GET', `/knowledge/${clicked}`)).title !== atFirst, 'the case')
  const withTest = await asked(TEST_QUESTION, ids.country_road)
  await ask(ann, 'PUT', `${withTest}/settled`, { settled: true }) // so that nobody has to look at it in the other pictures
  // The assistant asks back. How it waits is kept for a picture, because the lists of files would show it too.
  const unclear = `/measurements/${ids.roadworks}/ai/analyses`
  const back = await ask(ann, 'POST', unclear, { question: UNCLEAR_QUESTION })
  await answered(ann, `${unclear}/${back.id}`)
  const asking = await ask(ann, 'GET', `${unclear}/${back.id}`)
  await ask(ann, 'POST', `${unclear}/${back.id}/answers`, { step: asking.steps.at(-1).id, answers: ['The lane functions from 70 s on', 'No. It is still the first windshield'] })
  await answered(ann, `${unclear}/${back.id}`)
  await ask(ann, 'PUT', `${unclear}/${back.id}/settled`, { settled: true })
  for (const x of [PLACE_QUESTION, CODE_QUESTION]) await asked(x, ids.country_road, { code })
  const hardest = (await asked('When does the car brake the hardest?', ids.city)).split('/').at(-1)
  await asked('How fast was it then, and how long did it need to stop?', ids.city, { after: hardest })
  // The archive: one answer is confirmed, and one is not.
  const analysis_id = (await asked('Why does the front left wheel lock in the third brake test?', lost[0])).split('/').at(-1)
  await ask(ann, 'PUT', `/knowledge/${solvedId}`, { ...solved, analysis_id, cause_number: 0, evidence: ['E6', 'E7', 'E8'] }) // the server has looked at two other places first
  await asked('Why does the steering wheel vibrate with the old wheels?', lost[1])
  for (const action of ['delete', 'remove']) await ask(ann, 'POST', '/measurements/bulk', { ids: lost, action })
  await until(async () => (await ask(ann, 'GET', `/kept-analyses${know}`)).total === 2, 'the archive')
  // Standard questions, with a test before and one after somebody has written down a rule.
  const standard = `/ai/standard`
  for (const [recording, question, expected, ...tags] of [
    ['vehicle', 'Why does the front left wheel lock when the car stops?', 'The front left tire is worn', 'Model A'],
    ['motorway', 'Why does the steering wheel vibrate at 120 km/h?', 'A front tire has a flat spot after a hard stop'],
    ['vehicle', 'Why does the ABS work several times in the hard stop?', 'The road is wet, so the tires have less grip than the brakes need'],
  ]) await ask(ann, 'POST', `${standard}/questions${know}`, { measurement_id: ids[recording], question, expected, tags })
  const tested = async (note) => {
    let x = await ask(ann, 'POST', `${standard}/tests${know}`, { note })
    while (x.answers.some((a) => !a.verdict)) {
      if (x.problem) throw new Error(x.problem)
      if (x.wait) await wait(300)
      x = await ask(ann, 'POST', `${standard}/tests/${x.id}/next${know}`)
    }
  }
  await tested('The first test')
  await ask(ann, 'POST', `/knowledge${know}`, { kind: 'rule', title: 'Vibration of the steering wheel', text: 'A tire can have a flat spot after a hard stop. Then the steering wheel vibrates from 100 km/h on.' })
  await tested('Rule about vibrations')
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
  // Two rules that do not fit together. This is kept for a picture, and the others do not show it. Then all answers were read too.
  const { id: second } = await ask(ann, 'POST', `/knowledge${know}`, { kind: 'rule', title: 'Lowest voltage', text: 'BatteryVoltage must stay above 9 V.' })
  const conflicts = await until(async () => {
    const found = await ask(ann, 'GET', `/graph/conflicts${know}`)
    return found.length && !(await ask(ann, 'GET', `/graph${know}`)).comparing && found
  }, 'the contradiction')
  await ask(ann, 'DELETE', `/knowledge/${second}`)
  return { asking, conflicts }
}
