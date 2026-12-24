import { expect, it } from 'vitest'
import type { SurroundingsData } from '../../api/types'
import { alertsOf, chipText, functionsAt, happens } from './functions'

const MEANS = ['off', 'standby', 'active', 'override', 'fault', 'no warning', 'warning', 'strong warning', 'warning left', '']
const n = (means: string) => { const i = MEANS.indexOf(means); return [i, i, i] }
const at = (functions: SurroundingsData['functions']) => functionsAt({
  status: 'ready', t_ns: [0, 5e7, 1e8], objects: [], lanes: {}, signs: [], lights: [], spaces: {}, road: {}, limit: {}, health: {}, functions, texts: MEANS.map((x) => x || 'Level B'), means: MEANS, notes: [],
}, 0)
const same = (v: number) => [v, v, v]

it('shows a warning at its side of the car', () => {
  const [bsw, rcta] = at({ rcta: { state: n('active'), warning_right: n('strong warning') }, bsw: { state: n('active'), warning_left: n('warning'), warning_right: n('no warning') } })
  expect([bsw!.status, bsw!.tone, bsw!.alerts]).toEqual(['Warning left', 'warning', [{ where: 'left', strong: false }]])
  expect([rcta!.status, rcta!.tone, rcta!.alerts]).toEqual(['Warning right', 'strong', [{ where: 'rear_right', strong: true }]])
  // One signal for both sides
  expect(at({ ldw: { warning: n('warning left') } })[0]!.alerts).toEqual([{ where: 'line_left', strong: false }])
  expect(at({ bsw: { warning: n('warning') } })[0]!.alerts.map((x) => x.where)).toEqual(['left', 'right'])
})

it('does not take "active" for a warning when the car has a signal for the warning', () => {
  expect(at({ bsw: { state: n('active'), warning_left: n('no warning') } })[0]).toMatchObject({ status: 'Active', alerts: [] })
  expect(at({ fcw: { state: n('active') } })[0]!.alerts).toEqual([{ where: 'front', strong: false }])
  expect(at({ lka: { state: n('active') } })[0]!.alerts).toEqual([]) // it steers, which is no warning
})

it('says how strongly the car brakes, whatever sign the signal has', () => {
  for (const v of [-6, 6]) {
    const [aeb] = at({ aeb: { state: n('active'), acceleration: same(v), ttc: same(0.8) } })
    expect(aeb).toMatchObject({ status: 'Brakes', tone: 'strong', alerts: [{ where: 'front', strong: true }] })
    expect(aeb!.facts).toContainEqual(['Wanted braking', '6.0 m/s²'])
  }
  expect(at({ aeb: { active: same(1) } })[0]).toMatchObject({ status: 'Brakes' })
  expect(at({ aeb: { active: same(0) } })[0]).toMatchObject({ status: 'Not active', alerts: [] })
})

it('writes only what happens now into the picture', () => {
  const all = at({
    acc: { state: n('active'), set_speed: same(130 / 3.6) }, fcw: { state: n('fault'), warning: n('warning') }, aeb: { state: n('standby') }, ldw: { state: n('off') }, lka: { state: n('override') },
  })
  expect(all.map((x) => x.status)).toEqual(['Active', 'Fault', 'Standby', 'Off', 'Driver overrides'])
  expect(happens(all).map(chipText)).toEqual(['ACC: active, 130 km/h', 'FCW: fault'])
  expect(alertsOf(all)).toEqual([]) // a function with a fault is not to be trusted
})

it('keeps a text that it does not know, and shows the strongest mark of each place', () => {
  expect(at({ acc: { state: n('') } })[0]).toMatchObject({ status: 'Level B', tone: 'quiet' })
  expect(at({ acc: { state: [null, null, null] } })).toEqual([])
  const all = at({ fcw: { warning: n('warning') }, aeb: { state: n('active') } })
  expect(alertsOf(all)).toEqual([{ where: 'front', strong: true }])
})
