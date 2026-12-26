import { beforeEach, expect, it, vi } from 'vitest'
import type { Group, SignalInfo } from '../../api/types'
import { apply, capture, createComputed, parseDisplay } from './display'
import { findSignal } from './compare'
import { choose, readSession, restoreSession, saveSession, sendSession } from './session'
import { openRecording } from './shortcuts'
import { useWorkspace } from './store'

const saveComputed = vi.hoisted(() => vi.fn())
const saveView = vi.hoisted(() => vi.fn())
vi.mock('../../api/client', () => ({ api: { saveComputed, saveView }, ApiError: Error }))

const signal = (id: string, name: string, more: Partial<SignalInfo> = {}) => ({ id, name, unit: 'V', kind: 'numeric', discrete: false, value_table: null, formula: null, inputs: null, ...more }) as unknown as SignalInfo
const group = (id: string, name: string, signals: SignalInfo[], more: Partial<Group> = {}): Group => ({ id, name, kind: 'native', source: '', sample_count: 10, state: 'READY', signals, ...more }) as Group
/** The same signals in two recordings. The IDs are always different. */
const recording = (n: string) => [
  group(`${n}g1`, 'Engine', [signal(`${n}a`, 'Speed'), signal(`${n}b`, 'Torque'), signal(`${n}s`, 'Gear', { discrete: true, value_table: { 1: 'First' } })]),
  group(`${n}g2`, 'Brake', [signal(`${n}c`, 'Pressure')]),
]
const withPower = (n: string) => [...recording(n), group(`${n}g3`, 'Power', [signal(`${n}p`, 'Power', { formula: 'n * m', inputs: { n: `${n}a`, m: `${n}b` } })], { kind: 'computed' })]
const state = () => useWorkspace.getState()
const names = () => state().panes.map((p) => p.signals.map((id) => state().signals[id]!.name))

beforeEach(() => {
  const saved = new Map<string, string>()
  const storage = { getItem: (k: string) => saved.get(k) ?? null, setItem: (k: string, v: string) => { saved.set(k, v); Object.assign(storage, { [k]: v }) }, removeItem: (k: string) => { saved.delete(k); delete (storage as Record<string, unknown>)[k] } }
  vi.stubGlobal('localStorage', storage)
  saveComputed.mockReset()
  state().reset()
  state().setDuration(1000)
})

function draw(groups: Group[]) {
  const [engine, brake] = groups
  state().addMany([0, 1, 2].map((i) => ({ signal: engine!.signals[i]!, group: engine! })))
  state().add(brake!.signals[0]!, brake!)
}

it('opens a display with another recording', () => {
  const [one, two] = [recording('1'), recording('2')]
  draw(one)
  const [lane] = state().panes
  state().setStyle(['1b'], { color: 5, width: 3 })
  useWorkspace.setState({ yRanges: { [`${lane!.id}|unit:V`]: [0, 5], [`${lane!.id}|state:1s`]: [1, 6] }, bands: { [lane!.id]: ['1b', '1a'] }, yAxis: false })
  const display = parseDisplay(JSON.parse(JSON.stringify(capture(state(), one))))!

  state().reset()
  expect(apply(display, two)).toEqual([])
  expect(names()).toEqual([['Speed', 'Torque', 'Gear'], ['Pressure']])
  const id = state().panes[0]!.id
  expect(state().yRanges).toEqual({ [`${id}|unit:V`]: [0, 5], [`${id}|state:2s`]: [1, 6] })
  expect(state().bands).toEqual({ [id]: ['2b', '2a'] })
  expect(state().signals['2b']).toMatchObject({ color: 5, style: { width: 3 }, groupId: '2g1' })
  expect(state().yAxis).toBe(false)
})

it('names what a recording does not have, and leaves empty lanes out', () => {
  draw(recording('1'))
  const display = capture(state(), recording('1'))
  expect(apply(display, recording('2').slice(0, 1))).toEqual(['Pressure'])
  expect(names()).toEqual([['Speed', 'Torque', 'Gear']])
})

it('finds a signal in another group only when its name is unique', () => {
  const ref = { name: 'Speed', group: 'Old', source: '' }
  expect(findSignal(ref, recording('1'))?.signal.id).toBe('1a')
  expect(findSignal(ref, [...recording('1'), group('x', 'Other', [signal('y', 'Speed')])])).toBeNull()
  expect(findSignal(ref, [group('x', 'Old', [signal('y', 'Speed')], { sample_count: 0 })])).toBeNull()
})

it('creates the computed signals of a display where they are missing', async () => {
  const groups = withPower('1')
  state().add(groups[2]!.signals[0]!, groups[2]!)
  const display = capture(state(), groups)
  expect(display.computed).toHaveLength(1)

  saveComputed.mockResolvedValue({})
  const now = await createComputed(display, 'two', recording('2'), async () => withPower('2'))
  expect(saveComputed).toHaveBeenCalledExactlyOnceWith('two', { name: 'Power', unit: 'V', formula: 'n * m', inputs: { n: '2a', m: '2b' } })
  expect(apply(display, now)).toEqual([])
  await createComputed(display, 'two', now, async () => now) // is there already
  expect(saveComputed).toHaveBeenCalledOnce()
  await createComputed(display, 'three', recording('3').slice(1), async () => []) // no inputs
  expect(saveComputed).toHaveBeenCalledOnce()
})

it('does not trust what was saved', () => {
  for (const bad of [null, 1, [], {}, { version: 2, panes: [] }, { version: 1, panes: [{}] }, { version: 1, panes: [{ signals: [{ name: 'x' }] }] }]) expect(parseDisplay(bad)).toBeNull()
  expect(parseDisplay({ version: 1, panes: [], method: 'x', yAxis: 'yes' })).toMatchObject({ method: 'previous', yAxis: true, computed: [] })
})

it('opens a recording as it was left', () => {
  const groups = recording('1')
  openRecording('m', false)
  draw(groups)
  useWorkspace.setState({ view: { start: 100, end: 200 }, probes: { p1: 120, p2: 180 }, probeCount: 1 })
  saveSession('m', groups)
  state().reset()
  restoreSession(readSession('other'), groups)
  expect(state().panes).toEqual([])
  restoreSession(readSession('m'), groups)
  expect(names()).toEqual([['Speed', 'Torque', 'Gear'], ['Pressure']])
  expect(state()).toMatchObject({ view: { start: 100, end: 200 }, probes: { p1: 120, p2: 180 }, probeCount: 1, full: { start: 0, end: 1000 } })
})

it('takes the state of the server, unless it did not get the last changes', () => {
  const [old, late] = [{ at: 1 }, { at: 5 }]
  expect(choose(null, null, 'ann')).toBeNull()
  expect(choose({ ...late, user: 'ann', sent: true }, old, 'ann')).toBe(old) // the clock of the other PC is behind
  const unsent = { ...late, user: 'ann' }
  expect(choose(unsent, old, 'ann')).toBe(unsent)
  expect(choose(unsent, { at: 9 }, 'ann')).toEqual({ at: 9 })
  expect(choose(unsent, null, 'bob')).toBeNull() // of somebody else
  expect(choose(late, null, 'bob')).toBe(late) // from before the server had them
  expect(choose(late, old, 'bob')).toBe(old)
})

it('sends the last state to the server and remembers that it has arrived', async () => {
  const groups = recording('1')
  openRecording('m', false)
  draw(groups)
  saveView.mockRejectedValueOnce(new Error('offline')).mockResolvedValue(undefined)
  saveSession('m', groups)
  await sendSession()
  expect(readSession('m')).toMatchObject({ begun: true })
  expect(readSession('m')!.sent).toBeUndefined()
  saveSession('m', groups)
  await sendSession(true)
  expect(saveView).toHaveBeenLastCalledWith('m', expect.objectContaining({ version: 1, begun: true }), true)
  expect(saveView.mock.lastCall![1]).not.toHaveProperty('user')
  expect(readSession('m')!.sent).toBe(true)
  await sendSession() // nothing new
  expect(saveView).toHaveBeenCalledTimes(2)
})

it('keeps the sessions of the last 30 recordings', () => {
  vi.useFakeTimers()
  for (let i = 0; i < 35; i++) { vi.setSystemTime(1000 + i); saveSession(`m${i}`, []) }
  vi.useRealTimers()
  expect(Object.keys(localStorage).filter((k) => k.startsWith('session:'))).toHaveLength(30)
  expect(localStorage.getItem('session:m0')).toBeNull()
  expect(localStorage.getItem('session:m34')).not.toBeNull()
})
