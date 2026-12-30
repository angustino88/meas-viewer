import { beforeEach, expect, it, vi } from 'vitest'
import type { Group, SignalInfo } from '../../api/types'
import { newCondition, resetEvents, useEvents } from '../analysis/events'
import { resetValues, useHistogram } from '../analysis/values'
import { useVehicle } from '../analysis/vehicle'
import { resetXy, useXy } from '../analysis/xy'
import { useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { lookNow, parseLook, showLook, textOf } from './look'

vi.mock('../../api/client', () => ({ api: {}, ApiError: Error }))

const signal = (id: string, name: string) => ({ id, name, unit: 'V', kind: 'numeric', discrete: false, value_table: null, formula: null, inputs: null }) as unknown as SignalInfo
const groups = [
  { id: 'g1', name: 'Engine', kind: 'native', source: '', sample_count: 10, state: 'READY', signals: [signal('a', 'Speed'), signal('b', 'Torque')] },
  { id: 'g2', name: 'Brake', kind: 'native', source: '', sample_count: 10, state: 'READY', signals: [signal('c', 'Pressure')] },
] as unknown as Group[]
const state = () => useWorkspace.getState()
const travel = () => parseLook(JSON.parse(JSON.stringify(lookNow(groups))))!
const show = (look: ReturnType<typeof travel>, last: typeof look | null = null) => showLook(look, last, () => groups, () => false)

beforeEach(() => {
  const saved = new Map<string, string>()
  vi.stubGlobal('localStorage', { getItem: (k: string) => saved.get(k) ?? null, setItem: (k: string, v: string) => saved.set(k, v), removeItem: (k: string) => saved.delete(k) })
  resetEvents(); resetXy(); resetValues()
  state().reset()
  state().setDuration(1000)
  state().add(groups[0]!.signals[0]!, groups[0]!)
  state().add(groups[1]!.signals[0]!, groups[1]!)
})

it('shows the same in another window', async () => {
  useWorkspace.setState({ view: { start: 100, end: 300 }, probes: { p1: 120, p2: 250 }, probeCount: 1, selected: ['a', 'c'], active: 'a', show: 'color' })
  useVehicle.setState({ view: 'path', whole: true })
  const look = travel()
  state().reset()
  state().setDuration(1000)
  useVehicle.setState({ view: null, whole: false })
  await show(look)
  expect(state().panes.map((p) => p.signals)).toEqual([['a'], ['c']])
  expect(state()).toMatchObject({ view: { start: 100, end: 300 }, probes: { p1: 120, p2: 250 }, probeCount: 1, active: 'a', show: 'color' })
  expect([...state().selected].sort()).toEqual(['a', 'c'])
  expect(useVehicle.getState()).toMatchObject({ view: 'path', whole: true })
  expect(textOf(travel())).toBe(textOf(look))
})

it('leaves lanes as they are when they hold the same signals', async () => {
  const [first, second] = state().panes.map((p) => p.id)
  const before = travel()
  state().add(groups[0]!.signals[1]!, groups[0]!)
  useWorkspace.setState({ yRanges: { [`${second}|unit:V`]: [0, 5] } })
  const after = travel()
  await show(before)
  await show(after, before)
  expect(state().panes.map((p) => p.id).slice(0, 2)).toEqual([first, second])
  expect(state().panes).toHaveLength(3)
  expect(state().yRanges).toEqual({ [`${second}|unit:V`]: [0, 5] })
})

it('changes only what has changed there', async () => {
  const before = travel()
  useWorkspace.setState({ probes: { p1: 5, p2: 10 } })
  const after = travel()
  await show(before)
  const { panes } = state()
  useLayout.setState({ help: true })
  await show(after, before)
  expect(state().panes).toBe(panes)
  expect(state().probes).toEqual({ p1: 5, p2: 10 })
})

it('empties the panels in which nothing is chosen in the other window', async () => {
  const speed = groups[0]!.signals[0]!
  const empty = travel()
  useEvents.setState({ draft: { conditions: [{ ...newCondition(speed), value: '5' }], match: 'any', least: '1' } })
  useXy.setState({ x: 'a', y: 'c', range: 'view' })
  useHistogram.setState({ signal: 'a' })
  const chosen = travel()
  expect(chosen.panels).toMatchObject({ events: { match: 'any' }, xy: { x: { name: 'Speed' } }, histogram: { signal: { name: 'Speed' } } })
  await show(chosen)
  await show(empty, chosen)
  expect(useEvents.getState().draft.conditions.some((c) => c.signal)).toBe(false)
  expect(useXy.getState()).toMatchObject({ x: null, y: null })
  expect(useHistogram.getState().signal).toBeNull()
  expect(textOf(travel())).toBe(textOf(empty))
})

it('sends "everything" as such, because not every window knows the same length', async () => {
  const look = travel()
  expect(look.time.view).toBeNull()
  state().reset()
  state().setDuration(400)
  await show(look)
  expect(state().view).toEqual(state().full)
  expect(state().full).toEqual({ start: 0, end: 1000 })
})

it('takes nothing that it does not understand', () => {
  expect(parseLook(null)).toBeNull()
  expect(parseLook({ display: 3 })).toBeNull()
  const look = JSON.parse(JSON.stringify(lookNow(groups)))
  expect(parseLook({ ...look, time: { view: { start: 5, end: 1 }, probes: 'x' }, compared: [{ id: '../x', letter: 'B', offset: 0 }], vehicle: { view: 'new', camera3d: { from: [1], to: 2 } }, chosen: null, length: -1 }))
    .toMatchObject({ time: { view: null, probes: null, probeCount: 2, activeProbe: 'p1' }, compared: [], vehicle: { view: null, camera3d: null, hidden: [] }, chosen: { selected: [], show: 'all' }, length: null })
})

it('shares the parts of the car, and takes only what makes sense', () => {
  const look = JSON.parse(JSON.stringify(lookNow(groups)))
  const vehicle = (x: object) => parseLook({ ...look, vehicle: { view: 'parts', ...x } })!.vehicle
  expect(vehicle({ part: { kind: 'part', id: 'hood' }, apart: 0.5, through: false })).toMatchObject({ view: 'parts', part: { kind: 'part', id: 'hood' }, apart: 0.5, through: false })
  expect(vehicle({ part: { kind: 'x', id: 'hood' }, apart: 7 })).toMatchObject({ part: null, apart: 1, through: true })
})
