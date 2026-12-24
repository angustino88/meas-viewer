import { expect, it } from 'vitest'
import type { VehicleData } from '../../api/types'
import { clusterOf, clusterText, gearOf, steeringText } from './cluster'
import type { Does } from './functions'
import type { Pose } from './vehicle'

const data = { wheel: [0.1], braking: [true], lamps: { left: [true], low_beam: [false] } } as unknown as VehicleData
const pose: Pose = { x: 0, y: 0, heading: 0, wheel: 0.1, braking: true, backwards: false, slips: [], lamps: ['left'], index: 0, way: 0, speed: 10 }
const does = (key: Does['key'], short: string, status: string, tone: Does['tone']): Does => ({ key, short, title: '', status, tone, alerts: [], facts: [] })
const at = (more: object = {}) => clusterOf({ data, pose, ratio: 15, gear: 'D', limits: [{ sensor: '', text: '30 km/h', from: '' }], functions: [], known: [], ...more })

it('writes the gear as short as a real dashboard', () => {
  const all = { P: 'P|Park|GearPark', R: 'R|Reverse|Gear_R|R-Gang|Gear_Rear', N: 'N|Neutral|GearNeutral', D: 'D|Drive|forward|Gear_D', 3: '3|Gear 3|Gear_3', D3: 'D3|d3', '': 'SNA|invalid|Between_R_and_N|Not_Reverse|' }
  for (const [short, texts] of Object.entries(all)) for (const text of texts.split('|')) expect([text, gearOf(text, false)]).toEqual([text, short])
  expect(gearOf('7', true)).toBe('R') // the server knows that this number is the reverse gear
})

it('has the instruments, but not those without a signal', () => {
  const c = at()
  expect(c).toMatchObject({ speed: 36, gear: 'D', brake: true, limit: '30 km/h', lamps: [{ name: 'low_beam', on: false }, { name: 'left', on: true }], functions: [], message: null })
  expect(c.steering).toBeCloseTo(85.9, 1)
  expect(clusterText(c)).toBe('Dashboard, 36 km/h, speed limit 30 km/h, gear D, steering wheel 86° left, brake pressed, left turn signal')
  expect(at({ data: { wheel: null, braking: null, lamps: {} } })).toMatchObject({ steering: null, brake: null, lamps: [] })
  expect(at({ pose: { ...pose, speed: -2, backwards: true } })).toMatchObject({ speed: 7.2, gear: 'R' })
  expect(at({ pose: null })).toMatchObject({ speed: null, gear: '', brake: null, steering: null })
})

it('says the most important thing that a function does', () => {
  const [acc, fcw, aeb, bsw] = [does('acc', 'ACC', 'Active', 'active'), does('fcw', 'FCW', 'Warning', 'strong'), does('aeb', 'AEB', 'Brakes', 'strong'), does('bsw', 'BSW', 'Warning left', 'warning')]
  const c = at({ functions: [acc, fcw, aeb, bsw], known: ['acc', 'fcw', 'aeb', 'ldw', 'bsw'] })
  expect(c.message).toEqual({ text: 'AEB: brakes', tone: 'strong' })
  expect(c.functions.map((x) => x.tone)).toEqual(['active', 'strong', 'strong', 'quiet', 'warning']) // LDW says nothing now, but keeps its place
  expect(at({ functions: [acc, bsw] }).message?.text).toBe('BSW: warning left')
  expect(at({ functions: [acc] }).message?.text).toBe('ACC: active')
})

it('says to which side the steering wheel is turned', () => {
  expect([90.4, -12, 0.2, -0.2].map(steeringText)).toEqual(['90° left', '12° right', '0°', '0°'])
})
