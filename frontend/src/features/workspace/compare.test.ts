import { beforeEach, expect, it, vi } from 'vitest'
import { queryClient } from '../../api/queryClient'
import type { Group, Measurement, SignalInfo } from '../../api/types'
import { addBeside, addRecording, drawSame, findDragged, realOffset, mainFirst, partners } from './compare'
import { askAll, partsOf, readSeries } from './data'
import { apply, capture, parseDisplay } from './display'
import { useLayout } from './shortcuts'
import { useWorkspace } from './store'

const api = vi.hoisted(() => ({ open: vi.fn(), channels: vi.fn(), signals: vi.fn() }))
vi.mock('../../api/client', () => ({ api }))

const signal = (id: string, name: string) => ({ id, name, unit: 'V', kind: 'numeric', discrete: false, value_table: null, formula: null }) as unknown as SignalInfo
const groups = (n: string, ...names: string[]) => [{ id: `${n}g`, name: 'Engine', source: '', kind: 'native', sample_count: 5, signals: names.map((x) => signal(n + x, x)) }] as unknown as Group[]
const A = groups('a', 'Speed', 'Torque')
const B = groups('b', 'Speed', 'Gear')
const s = () => useWorkspace.getState()

beforeEach(async () => {
  vi.stubGlobal('localStorage', { getItem: () => null, setItem: () => {} })
  s().reset()
  queryClient.clear()
  queryClient.setQueryData(['channels', 'A'], A)
  api.open.mockResolvedValue({ filename: 'b.mf4', format: 'mf4', start_time_ns: null, duration_ns: 500 })
  api.channels.mockResolvedValue(B)
  s().setDuration(1000)
  s().addMany(A[0]!.signals.map((signal) => ({ signal, group: A[0]! })))
  await addRecording('B')
})

it('draws the same signals in the same lane, in other colors', () => {
  expect(drawSame('A', 'B')).toBe(1)
  expect(s().panes.map((p) => p.signals)).toEqual([['aSpeed', 'aTorque', 'bSpeed']])
  expect(s().signals.bSpeed).toMatchObject({ recording: 'B', color: 2 })
  expect(drawSame('A', 'B')).toBe(0)
  expect(findDragged(new Set(['bGear', 'aSpeed']), 'A').map((x) => [x.signal.id, x.recording])).toEqual([['aSpeed', null], ['bGear', 'B']])
})

it('covers the time of all recordings, wherever they are moved', () => {
  expect(s().full).toEqual({ start: 0, end: 1000 })
  s().shift('B', 800)
  expect(s()).toMatchObject({ full: { start: 0, end: 1300 }, view: { start: 0, end: 1300 } })
  s().shift('B', -200)
  expect(s().full).toEqual({ start: -200, end: 1000 })
  s().setProbe('p1', -150)
  s().setView({ start: -100, end: 100 })
  s().setDuration(700, 'B') // the rest of the file is read now
  expect(s().full).toEqual({ start: -200, end: 1000 })
  s().uncompare('B')
  expect(s()).toMatchObject({ full: { start: 0, end: 1000 }, view: { start: 0, end: 200 }, probes: { p1: 0 } })
})

it('goes back only to times that still exist', () => {
  s().shift('B', 9000)
  s().rescale({ view: { start: 9000, end: 9400 } })
  s().rescale({ view: { start: 100, end: 200 } })
  s().uncompare('B')
  s().back()
  expect(s().view).toEqual({ start: 600, end: 1000 })
})

it('removes a recording with its signals and gives its letter to the next one', async () => {
  drawSame('A', 'B')
  await addRecording('C')
  expect(s().compared.map((c) => c.letter)).toEqual(['B', 'C'])
  s().uncompare('B')
  expect(Object.keys(s().signals)).toEqual(['aSpeed', 'aTorque'])
  await addRecording('D')
  expect(s().compared.map((c) => [c.id, c.letter])).toEqual([['D', 'B'], ['C', 'C']])
})

it('keeps the signals of other recordings when the list of the open one changes', () => {
  drawSame('A', 'B')
  s().removeGroups(new Set())
  expect(Object.keys(s().signals)).toEqual(['bSpeed'])
})

it('asks every recording in its own time and answers in the time of the graph', async () => {
  drawSame('A', 'B')
  s().shift('B', 200)
  api.signals.mockImplementation(async (id: string, body: { signal_ids: string[] }) => ({ duration_ns: id === 'A' ? 1000 : 500, signals: body.signal_ids.map((x) => ({ id: x, status: 'ready', t_ns: [10, 20] })) }))
  const parts = partsOf('A', ['bSpeed', 'aSpeed', 'notDrawn'], s().signals, s().compared)
  expect(parts).toEqual([{ id: 'A', offset: 0, ids: ['aSpeed', 'notDrawn'] }, { id: 'B', offset: 200, ids: ['bSpeed'] }])
  const { signals, durations } = await readSeries(parts, { start: 100, end: 300 }, 500)
  expect(api.signals.mock.calls.map(([id, body]) => [id, body.start_ns, body.end_ns])).toEqual([['A', 100, 300], ['B', -100, 100]])
  expect(signals.map((x) => 't_ns' in x && x.t_ns)).toEqual([[10, 20], [10, 20], [210, 220]])
  expect(durations).toEqual({ A: 1000, B: 500 })
})

it('shows what it can when one recording fails', async () => {
  const parts = [{ id: 'A', offset: 0, ids: ['a'] }, { id: 'B', offset: 0, ids: ['b'] }]
  const ask = async ({ id }: { id: string }) => { if (id === 'B') throw new Error('Gone.'); return [{ id: 'a', status: 'ready' }] }
  expect(await askAll(parts, ask)).toEqual([{ id: 'a', status: 'ready' }, { id: 'b', status: 'failed', error: 'Gone.' }])
  await expect(askAll(parts, async () => { throw new Error('Offline') })).rejects.toThrow('Offline')
})

it('keeps the recording of each signal in a display', () => {
  drawSame('A', 'B')
  const display = parseDisplay(JSON.parse(JSON.stringify(capture(s(), A))))!
  expect(apply(display, A)).toEqual([])
  expect(s().panes[0]!.signals).toEqual(['aSpeed', 'aTorque', 'bSpeed'])
  expect(s().signals.bSpeed!.recording).toBe('B')
  s().uncompare('B')
  expect(apply(display, A)).toEqual(['Speed (B)'])
})

it('knows the real distance only for start times that can be compared', () => {
  const at = (ns: string | null, canLog = false) => ({ start_time_ns: ns, canLog })
  expect(realOffset(at('1700000000000000001'), at('1700000010000000003'))).toBe(10_000_000_002)
  expect(realOffset(at('1700000000000000000'), at(null))).toMatch(/does not say/)
  expect(realOffset(at('1700000000000000000'), at('1800000000000000000'))).toMatch(/more than a day/)
})

it('puts a bus log and a measurement file together, although only one of them knows the time zone', () => {
  const start = 1_700_000_000_000_000_000n
  const zone = -new Date(Number(start / 1_000_000n)).getTimezoneOffset() * 60e9
  const file = (canLog: boolean, later: number, duration: number | null = 120e9) => ({ start_time_ns: String(start + BigInt(later)), canLog, duration })
  // As this PC: the log has the local time in it
  expect(realOffset(file(true, zone), file(false, -3e9))).toBe(-3e9)
  expect(realOffset(file(false, 0), file(true, zone + 5e9))).toBe(5e9)
  // In another zone, only one of them fits
  const elsewhere = zone + 5 * 3600e9
  expect(realOffset(file(true, elsewhere), file(false, -3e9))).toBe(-3e9)
  expect(realOffset(file(true, elsewhere), file(false, -3e9, null))).toBe(-3e9)
  // A quarter of an hour apart in every zone is another drive, or one of the clocks was wrong
  expect(realOffset(file(true, elsewhere), file(false, 400e9))).toMatch(/time zone/)
})

const listed = (id: string, filename: string, more: Partial<Measurement> = {}) => ({ id, filename, format: filename.split('.').at(-1), status: 'READY', workspace_id: 'w', ...more }) as Measurement

it('knows which files are of one drive by their names', () => {
  const [log, ecu] = [listed('1', 'Drive_01.blf'), listed('2', 'drive_01.mf4')]
  const found = partners([log, ecu, listed('3', 'drive_02.blf'), listed('4', 'other.mf4'), listed('5', 'other.mdf'), listed('6', 'drive_02.mf4', { workspace_id: 'x' })])
  expect([...found.keys()].sort()).toEqual(['1', '2'])
  expect(found.get('1')).toBe(ecu)
  expect(mainFirst([ecu, log])).toEqual([log, ecu])
  expect(mainFirst([ecu, listed('4', 'other.mf4')])[0]).toBe(ecu)
})

it('puts files that were recorded together where they were, and all others at the same start', async () => {
  s().reset()
  useLayout.setState({ measurementId: 'log' })
  const local = -new Date(1.7e12).getTimezoneOffset() * 60e9
  const at = (ns: number) => String(1_700_000_000_000_000_000n + BigInt(ns))
  const files: Record<string, object> = {
    log: { filename: 'a.blf', format: 'blf', start_time_ns: at(local), duration_ns: 60e9 },
    ecu: { filename: 'a.mf4', format: 'mf4', start_time_ns: at(-3e9), duration_ns: null },
    later: { filename: 'b.blf', format: 'blf', start_time_ns: at(local + 3600e9), duration_ns: 60e9 },
  }
  api.open.mockImplementation(async (id: string) => ({ id, ...files[id] }))
  api.channels.mockResolvedValue([])
  await addBeside('log', ['ecu', 'later'])
  await addBeside('log', ['ecu']) // is there already
  expect(s().compared.map(({ id, letter, offset }) => [id, letter, offset])).toEqual([['ecu', 'B', -3e9], ['later', 'C', 0]])
})
