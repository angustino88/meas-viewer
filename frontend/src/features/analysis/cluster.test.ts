import { expect, it } from 'vitest'
import type { VehicleData } from '../../api/types'
import { accelerationAt, clockAt, type Cluster, clusterOf, clusterText, doorMessage, gapBars, gearOf, measured, steeringText, tauText } from './cluster'
import { sizeOf } from './clusterDrawing'
import type { Does } from './functions'
import type { Scene, Seen } from './surroundings'
import type { Pose } from './vehicle'

const data = { t_ns: [0], speed: [10], wheel: [0.1], braking: [true], lamps: { left: [true], low_beam: [false] } } as unknown as VehicleData
const pose: Pose = { x: 0, y: 0, heading: 0, wheel: 0.1, braking: true, backwards: false, slips: [], lamps: ['left'], open: [], index: 0, way: 0, speed: 10 }
const does = (key: Does['key'], short: string, status: string, tone: Does['tone'], facts: Does['facts'] = []): Does => ({ key, short, title: '', status, tone, alerts: [], facts })
const seen = (name: string, x: number, y = 0, more: Partial<Seen> = {}) => ({ name, x, y, length: 4, width: 1.8, height: 1.5, heading: 0, round: false, oncoming: false, predicted: false, ...more }) as Seen
const at = ({ functions = [], groups = [], ...more }: { functions?: Does[]; groups?: Seen[][] } & Partial<Parameters<typeof clusterOf>[0]> = {}): Cluster =>
  clusterOf({ data, pose, ratio: 15, gear: 'D', scene: { objects: [], groups, lines: [], mounted: [], limits: [{ sensor: '', text: '30 km/h', from: '' }], functions } as unknown as Scene, known: functions.map((x) => x.key), ...more })

it('writes the gear as short as a real dashboard', () => {
  const all = { P: 'P|Park|GearPark', R: 'R|Reverse|Gear_R|R-Gang|Gear_Rear', N: 'N|Neutral|GearNeutral', D: 'D|Drive|forward|Gear_D', 3: '3|Gear 3|Gear_3', D3: 'D3|d3', '': 'SNA|invalid|Between_R_and_N|Not_Reverse|' }
  for (const [short, texts] of Object.entries(all)) for (const text of texts.split('|')) expect([text, gearOf(text, false)]).toEqual([text, short])
  expect(gearOf('7', true)).toBe('R') // the server knows that this number is the reverse gear
})

it('has the instruments, but not those without a signal', () => {
  const c = at()
  expect(c).toMatchObject({ speed: 36, gear: 'D', brake: true, limit: '30 km/h', lamps: [{ name: 'low_beam', on: false }, { name: 'left', on: true }], signs: [], acc: null, message: null })
  expect(c.steering).toBeCloseTo(85.9, 1)
  expect(clusterText(c)).toBe('Dashboard, 36 km/h, speed limit 30 km/h, gear D, steering wheel 86° left, brake pressed, left turn signal')
  expect(at({ data: { ...data, wheel: null, braking: null, lamps: {} } })).toMatchObject({ steering: null, brake: null, lamps: [] })
  expect(at({ pose: { ...pose, speed: -2, backwards: true } })).toMatchObject({ speed: 7.2, gear: 'R' })
  expect(at({ pose: null, scene: null })).toMatchObject({ speed: null, gear: '', brake: null, steering: null, acceleration: null, others: [] })
})

it('shows the cruise control with its set speed, its distance and the car that it follows', () => {
  const facts: Does['facts'] = [['Set speed', '125 km/h'], ['Set time gap', '1.8 s'], ['Distance to target', '28 m']]
  const acc = (status: string, tone: Does['tone']) => does('acc', 'ACC', status, tone, facts)
  const groups = [[seen('Object', 34), seen('Truck', 34)], [seen('Car', 12, 3.5)], [seen('Pedestrian', 20)]]
  const c = at({ functions: [acc('Active', 'active')], groups })
  expect(c.acc).toEqual({ state: 'active', speed: '125 km/h', gap: 3, tau: '1.8 s', distance: '28 m', now: 2.8 })
  expect(c.others.filter((x) => x.target).map((x) => [x.kind, x.x])).toEqual([['truck', 32]]) // the camera knows its type, the radar does not
  expect(at({ functions: [acc('Active', 'active')] }).others).toMatchObject([{ kind: 'car', target: true }]) // no sensor is chosen, but it says how far
  expect(clusterText(c)).toContain('ACC active with 125 km/h, set time gap 1.8 s, now 2.8 s')
  const state = (status: string, tone: Does['tone'] = 'quiet') => at({ functions: [acc(status, tone)], groups }).acc!.state
  expect([state('Standby'), state('Driver overrides'), state('Off'), state('Not available'), state('Fault', 'fault')]).toEqual(['ready', 'paused', 'off', 'off', 'fault'])
  expect(at({ functions: [acc('Standby', 'quiet')], groups }).others.some((x) => x.target)).toBe(false)
  expect(at({ known: ['acc'], scene: null }).acc).toBeNull() // still loading
  expect(at({ known: ['acc'] }).acc).toMatchObject({ state: 'off', speed: '' }) // chosen, but it says nothing now
})

it('reads the distance of the cruise control as a level or in seconds', () => {
  expect(['1.0 s', '1.8 s', '2.2 s', '3', 'Level 4', '9', '0', '', 'Long'].map(gapBars)).toEqual([1, 3, 4, 3, 4, 5, null, null, null])
})

it('writes the time gap that is set, as the car sends it', () => {
  expect(['1.8 s', '3', 'Level 4', 'Long', '0', '0.0 s', ''].map(tauText)).toEqual(['1.8 s', 'Level 3', 'Level 4', 'Long', '', '', ''])
  const waits = at({ functions: [does('acc', 'ACC', 'Standby', 'quiet', [['Set time gap', '2']])], pose: { ...pose, speed: 0 } })
  expect(waits.acc).toMatchObject({ state: 'ready', tau: 'Level 2', gap: 2, now: null })
})

it('shows the engine speed, or the power of an electric car', () => {
  const instruments = (instruments: VehicleData['instruments'], telltales: VehicleData['telltales'] = {}) => at({ data: { ...data, instruments, telltales } })
  const petrol = instruments({ engine_speed: [2150], fuel_level: [48], coolant_temperature: [90], range: [360], outside_temperature: [-3], odometer: [61840.6] }, { check_engine: [true], abs: [false] })
  expect(petrol).toMatchObject({ dial: 'engine', engine: 2150, store: { kind: 'fuel', level: 48, low: false }, other: null, heat: { kind: 'coolant', degrees: 90, hot: false }, range: 360, outside: -3, odometer: 61840.6, telltales: [{ name: 'check_engine', on: true }, { name: 'abs', on: false }] })
  expect(clusterText(petrol)).toContain('engine 2150 rpm, fuel 48 %, coolant 90 °C, range 360 km, outside -3 °C, mileage 61841 km, engine warning')
  const electric = instruments({ power: [-42], battery_level: [9], battery_temperature: [28] })
  expect(electric).toMatchObject({ dial: 'power', engine: null, power: -42, store: { kind: 'battery', low: true }, heat: { kind: 'battery', hot: false } })
  expect(electric).not.toHaveProperty('odometer') // without a signal there is no room for it
  const hybrid = instruments({ power: [20], engine_speed: [1500], fuel_level: [50], battery_level: [80] })
  expect(hybrid).toMatchObject({ dial: 'power', engine: 1500, store: { kind: 'battery' }, other: { kind: 'fuel', level: 50 } })
  expect(instruments({ fuel_level: [15] }, { fuel_low: [true] }).store?.low).toBe(true) // the car knows better
  expect(instruments({ fuel_level: [60], coolant_temperature: [20] }, { fuel_low: [true], coolant_hot: [true] })).toMatchObject({ store: { low: false }, heat: { hot: false } }) // it only tests its lamps
  expect(instruments({ power: [1] }, { ready: [true], oil_pressure: [false], abs: [false] }).telltales.map((x) => x.name)).toEqual(['ready', 'abs']) // no engine, no oil
  expect(instruments({ coolant_temperature: [121] }).heat?.hot).toBe(true)
  expect(at()).toMatchObject({ dial: 'acceleration', store: null, heat: null, telltales: [], clock: null })
})

it('says how hard the car brakes, and how fast the steering wheel is turned', () => {
  const with_ = (instruments: VehicleData['instruments'], more: Partial<VehicleData> = {}, now = pose) => at({ data: { ...data, ...more, instruments }, pose: now })
  const c = with_({ brake_pressure: [62.4], pedal_pressure: [35.2], steering_speed: [-210] })
  expect(c).toMatchObject({ brake: true, pressure: 62.4, foot: 35.2, turns: 210 })
  expect(clusterText(c)).toContain('steering wheel 86° left, turned with 210 degrees per second, brake pressed, brake pressure 62 bar, 35 bar from the pedal')
  const rolls = clusterText(with_({ brake_pressure: [0.1], pedal_pressure: [0], steering_speed: [2] }, {}, { ...pose, braking: false }))
  expect(rolls).not.toMatch(/bar|turned/)
  expect(at()).not.toHaveProperty('pressure') // no signal is chosen
})

it('is slim, and always as high while the car drives', () => {
  const [calm, lit] = [false, true].map((on) => at({ clock: { date: '', time: '' }, data: { ...data, instruments: {}, telltales: { abs: [on] } } }))
  expect(sizeOf(lit!, false)).toEqual(sizeOf(calm!, false))
  expect(sizeOf(lit!, true)).toEqual(sizeOf(calm!, true))
  expect(sizeOf(lit!, false).height / sizeOf(lit!, true).height).toBeLessThan(0.4)
})

it('says which door is open, and warns while the car drives', () => {
  const text = (...open: Parameters<typeof doorMessage>[0]) => doorMessage(open, true, false)!.text
  expect([text('door_rr'), text('door_fl', 'door_fr'), text('trunk'), text('door_fl', 'trunk'), text('door_fl', 'door_rl', 'trunk', 'hood'), text()]).toEqual(['Door open, rear right', '2 doors open', 'Trunk open', 'Door and trunk open', '2 doors, trunk and hood open', 'Door open'])
  expect(doorMessage([], false, true)).toBeNull()
  const doors = { ...data, telltales: { door_rr: [true], hood: [false] } }
  const drives = at({ data: doors, pose: { ...pose, open: ['door_rr'] } })
  expect(drives).toMatchObject({ open: ['door_rr'], telltales: [{ name: 'door_open', on: true }], message: { text: 'Door open, rear right', strong: true } }) // one lamp for all of them
  expect(at({ data: doors, pose: { ...pose, speed: 0, open: ['door_rr'] } }).message?.strong).toBe(false)
  const also = (status: string, tone: Does['tone']) => at({ data: doors, pose: { ...pose, open: ['door_rr'] }, functions: [does('fcw', 'FCW', status, tone)] }).message?.text
  expect([also('Warning', 'strong'), also('Fault', 'fault')]).toEqual(['Collision warning', 'Door open, rear right'])
})

it('knows the date and the time at P1', () => {
  expect(clockAt('1766390470500000000', 600_000_000, false)).toEqual({ date: '22 Dec 2025', time: '08:01:11' })
  expect(clockAt(null, 0, false)).toBeNull()
})

it('warns in the words of a car, of the most important thing', () => {
  const [acc, fcw, aeb, bsw] = [does('acc', 'ACC', 'Active', 'active'), does('fcw', 'FCW', 'Warning', 'strong'), does('aeb', 'AEB', 'Brakes', 'strong'), does('bsw', 'BSW', 'Warning left', 'warning')]
  const c = at({ functions: [acc, fcw, aeb, bsw], known: ['acc', 'fcw', 'aeb', 'ldw', 'bsw'] })
  expect(c.message).toEqual({ text: 'Emergency braking', strong: true })
  expect(c.signs).toEqual([{ sign: 'collision', name: 'AEB', tone: 'strong' }, { sign: 'lane', name: 'LDW', tone: 'quiet' }, { sign: 'side', name: 'BSW', tone: 'warning' }])
  expect(at({ functions: [acc, fcw, bsw] }).message?.text).toBe('Collision warning')
  expect(at({ functions: [acc, bsw] }).message).toEqual({ text: 'Blind spot, left', strong: false })
  expect(at({ functions: [does('fcw', 'FCW', 'Fault', 'fault')] }).message).toEqual({ text: 'Check FCW', strong: false })
  expect(at({ functions: [acc] }).message).toBeNull()
})

it('knows how strongly the car brakes, also backwards', () => {
  const t_ns = Array.from({ length: 11 }, (_, i) => i * 1e8)
  expect(accelerationAt({ t_ns, speed: t_ns.map((t) => 20 - (8 * t) / 1e9) }, 5)).toBeCloseTo(-8)
  expect(accelerationAt({ t_ns, speed: t_ns.map((t) => -2 + t / 1e9) }, 5)).toBeCloseTo(-1)
  expect(accelerationAt({ t_ns, speed: t_ns.map(() => null) }, 5)).toBeNull()
  expect(accelerationAt({ t_ns, speed: null }, 5)).toBeNull()
  const g = { factor: -1, offset: 0, unit: 'g', values: {} }
  expect([measured(-3, 'm/s2', undefined, false), measured(-3, 'm/s²', undefined, true), measured(1, 'x', g, false)]).toEqual([-3, 3, -9.80665])
  expect([measured(-3, '', undefined, false), measured(null, 'm/s2', undefined, false)]).toEqual([null, null])
  expect(at({ acceleration: -4 }).acceleration).toBe(-4) // rather than from the speed
})

it('says to which side the steering wheel is turned', () => {
  expect([90.4, -12, 0.2, -0.2].map(steeringText)).toEqual(['90° left', '12° right', '0°', '0°'])
})
