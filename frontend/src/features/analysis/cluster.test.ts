import { expect, it } from 'vitest'
import type { VehicleData } from '../../api/types'
import { accelerationAt, type Cluster, clusterOf, clusterText, gapBars, gearOf, measured, steeringText } from './cluster'
import type { Does } from './functions'
import type { Scene, Seen } from './surroundings'
import type { Pose } from './vehicle'

const data = { t_ns: [0], speed: [10], wheel: [0.1], braking: [true], lamps: { left: [true], low_beam: [false] } } as unknown as VehicleData
const pose: Pose = { x: 0, y: 0, heading: 0, wheel: 0.1, braking: true, backwards: false, slips: [], lamps: ['left'], index: 0, way: 0, speed: 10 }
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
  const facts: Does['facts'] = [['Set speed', '125 km/h'], ['Time gap', '1.8 s'], ['Distance to target', '28 m']]
  const acc = (status: string, tone: Does['tone']) => does('acc', 'ACC', status, tone, facts)
  const groups = [[seen('Object', 34), seen('Truck', 34)], [seen('Car', 12, 3.5)], [seen('Pedestrian', 20)]]
  const c = at({ functions: [acc('Active', 'active')], groups })
  expect(c.acc).toEqual({ state: 'active', speed: '125 km/h', gap: 3, distance: '28 m' })
  expect(c.others.filter((x) => x.target).map((x) => [x.kind, x.x])).toEqual([['truck', 32]]) // the camera knows its type, the radar does not
  expect(at({ functions: [acc('Active', 'active')] }).others).toMatchObject([{ kind: 'car', target: true }]) // no sensor is chosen, but it says how far
  expect(clusterText(c)).toContain('ACC active with 125 km/h')
  const state = (status: string, tone: Does['tone'] = 'quiet') => at({ functions: [acc(status, tone)], groups }).acc!.state
  expect([state('Standby'), state('Driver overrides'), state('Off'), state('Not available'), state('Fault', 'fault')]).toEqual(['ready', 'paused', 'off', 'off', 'fault'])
  expect(at({ functions: [acc('Standby', 'quiet')], groups }).others.some((x) => x.target)).toBe(false)
  expect(at({ known: ['acc'], scene: null }).acc).toBeNull() // still loading
  expect(at({ known: ['acc'] }).acc).toMatchObject({ state: 'off', speed: '' }) // chosen, but it says nothing now
})

it('reads the distance of the cruise control as a level or in seconds', () => {
  expect(['1.0 s', '1.8 s', '2.2 s', '3', 'Level 4', '9', '0', '', 'Long'].map(gapBars)).toEqual([1, 3, 4, 3, 4, 5, null, null, null])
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
