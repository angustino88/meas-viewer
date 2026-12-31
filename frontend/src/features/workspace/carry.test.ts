import { beforeEach, expect, it, vi } from 'vitest'
import { queryClient } from '../../api/queryClient'
import type { Group, SignalInfo } from '../../api/types'
import { arrive, arriving, bringBack, leave, prepare, rebase, withOwnIdentifiers } from './carry'
import { capture, type Session } from './display'
import { addFiles, closeDeleted, closeFile, filesWith, keepOpen, openedFiles, openFile, openInTabs, openTogether, stepFile, useOpenFiles } from './openFiles'
import { parsePanels } from './panels'
import { openRecording, useLayout } from './shortcuts'
import { useWorkspace } from './store'

const saveComputed = vi.hoisted(() => vi.fn())
const channels = vi.hoisted(() => vi.fn())
vi.mock('../../api/client', () => ({ api: { saveComputed, channels }, ApiError: Error }))

const signal = (id: string, name: string, more: Partial<SignalInfo> = {}) => ({ id, name, unit: 'V', kind: 'numeric', discrete: false, value_table: null, formula: null, inputs: null, ...more }) as unknown as SignalInfo
const group = (id: string, name: string, signals: SignalInfo[], more: Partial<Group> = {}): Group => ({ id, name, kind: 'native', source: '', sample_count: 10, state: 'READY', signals, ...more }) as Group
const recording = (n: string, names: string[], where = 'Engine') => [group(`${n}g`, where, names.map((name) => signal(`${n}-${name}`, name)))]
const state = () => useWorkspace.getState()
const lanes = () => state().panes.map((p) => p.signals.map((id) => state().signals[id]!.name))

const [A, B, C] = ['a', 'b', 'c'].map((x) => x.repeat(32)) as [string, string, string]
const file = (id: string) => ({ id, filename: `${id[0]}.mf4`, format: 'mf4' as const })
const ALL = ['Speed', 'Torque', 'Gear']
const groups: Record<string, Group[]> = { [A]: recording('a', ALL), [B]: recording('b', ['Speed', 'Gear']), [C]: recording('c', ALL) }

/** As the page does it: the old file is left, the graph is emptied, and the next one comes. */
function change(from: string, to: string, duration: number | null = 1000, own: Partial<Session> | null = null) {
  const s = state()
  leave(from, { ...capture(s, groups[from]!), at: 0, full: null, view: s.view, probes: s.probes, probeCount: s.probeCount, panels: { bottom: useLayout.getState().bottom }, compared: s.compared.map(({ id, letter, filename, offset }) => ({ id, letter, filename, offset })) })
  s.reset()
  openRecording(to, false)
  if (duration) state().setDuration(duration)
  const carried = arriving(to)
  if (carried) arrive(carried, to, groups[to]!, own)
  return carried
}
function draw(id: string, ...names: string[]) {
  const [g] = groups[id]!
  for (const s of g!.signals) if (names.includes(s.name)) state().add(s, g!)
}

beforeEach(() => {
  vi.stubGlobal('location', { hash: '' })
  vi.stubGlobal('addEventListener', () => {})
  queryClient.setQueryData(['me'], { user: { id: 'ann' } })
  for (const id of [A, B, C]) queryClient.setQueryData(['channels', id], groups[id])
  openTogether([A, B, C].map(file))
  state().reset()
  openRecording(A, false)
  state().setDuration(1000)
})

it('shows the same signals, look, time, probes, selection and panel in the next file', () => {
  draw(A, ...ALL)
  state().setStyle(['a-Speed'], { color: 5, width: 3, high: 9 })
  useWorkspace.setState({ view: { start: 100, end: 300 }, probes: { p1: 150, p2: 250 }, probeCount: 1, selected: ['a-Gear', 'a-Speed'], active: 'a-Speed', yAxis: false })
  useLayout.setState({ bottom: 'histogram', legend: 333 })
  change(A, C)
  expect(lanes()).toEqual([['Speed'], ['Torque'], ['Gear']])
  expect(state()).toMatchObject({ view: { start: 100, end: 300 }, probes: { p1: 150, p2: 250 }, probeCount: 1, selected: ['c-Gear', 'c-Speed'], active: 'c-Speed', yAxis: false })
  expect(state().signals['c-Speed']).toMatchObject({ color: 5, style: { width: 3, high: 9 } })
  expect(useLayout.getState()).toMatchObject({ bottom: 'histogram', legend: 333 })
})

it('brings signals back that a file in between does not have', () => {
  draw(A, 'Speed', 'Torque')
  state().add(groups[A]![0]!.signals[2]!, groups[A]![0]!, state().panes[1]!.id) // Gear in the lane of Torque
  change(A, B)
  expect(lanes()).toEqual([['Speed'], ['Gear']])
  expect(useOpenFiles.getState().lost.panes).toMatchObject([{ at: 1, beside: ['Gear'], signals: [{ name: 'Torque' }] }])
  state().remove('b-Speed') // what is changed there counts everywhere
  change(B, C)
  expect(lanes()).toEqual([['Gear', 'Torque']])
  expect(useOpenFiles.getState().lost.panes).toEqual([])
})

it('keeps the lanes when a file has none of the signals, and finds them when they come', () => {
  const none = { ...groups, [B]: [] as Group[] }
  draw(A, ...ALL)
  const before = groups[B]!
  groups[B] = none[B]!
  change(A, B)
  expect(lanes()).toEqual([])
  bringBack(B, before) // a DBC file was attached
  expect(lanes()).toEqual([['Speed'], ['Gear']])
  expect(useOpenFiles.getState().lost.panes).toMatchObject([{ at: 1, signals: [{ name: 'Torque' }] }])
  groups[B] = before
  change(B, C)
  expect(lanes()).toEqual([['Speed'], ['Torque'], ['Gear']])
})

it('gives the time back that did not fit into a shorter file, unless it was changed there', () => {
  draw(A, 'Speed')
  useWorkspace.setState({ view: { start: 600, end: 900 }, probes: { p1: 200, p2: 800 } })
  change(A, B, 500)
  expect(state()).toMatchObject({ view: { start: 200, end: 500 }, probes: { p1: 200, p2: 500 } })
  state().setProbe('p1', 300)
  change(B, C)
  expect(state()).toMatchObject({ view: { start: 600, end: 900 }, probes: { p1: 300, p2: 800 } })
  change(C, B, 500)
  state().setView({ start: 0, end: 200 })
  change(B, C)
  expect(state().view).toEqual({ start: 0, end: 200 })
})

it('shows the whole recording when the whole one was shown, also when its length comes later', () => {
  draw(A, 'Speed')
  change(A, C, null)
  expect(state().view).toBeNull()
  state().setDuration(5000)
  expect(state().view).toEqual({ start: 0, end: 5000 })
  state().setView({ start: 1000, end: 2000 })
  change(C, A, null)
  state().setDuration(4000)
  expect(state().view).toEqual({ start: 1000, end: 2000 })
})

it('remembers what a signal is called in the first file', () => {
  const two = [...recording('a', ['Speed'], 'Front'), ...recording('x', ['Speed'], 'Rear')]
  queryClient.setQueryData(['channels', A], two)
  const saved = groups[A]!
  groups[A] = two
  state().add(two[1]!.signals[0]!, two[1]!)
  change(A, B) // only one Speed there, in another group
  expect(Object.keys(state().signals)).toEqual(['b-Speed'])
  change(B, A)
  expect(Object.keys(state().signals)).toEqual(['x-Speed'])
  groups[A] = saved
})

it('leaves files alone that are not open together, or not linked', () => {
  draw(A, 'Speed')
  expect(change(A, 'd'.repeat(32))).toBeNull()
  openRecording(A, false)
  draw(A, 'Speed')
  useOpenFiles.setState({ linked: false })
  expect(change(A, B)).toBeNull()
})

it('keeps the signals of the next file when nothing is drawn', () => {
  draw(C, 'Gear')
  const own = { ...capture(state(), groups[C]!) } as Partial<Session>
  state().reset()
  state().setDuration(1000)
  useWorkspace.setState({ view: { start: 10, end: 500 } })
  change(A, C, 1000, own)
  expect(lanes()).toEqual([['Gear']])
  expect(state().view).toEqual({ start: 10, end: 500 })
})

it('changes places with a recording to compare with', () => {
  const compared = [{ id: B, letter: 'B', filename: 'b.mf4', offset: 40 }, { id: C, letter: 'C', filename: 'c.mf4', offset: 100 }]
  expect(rebase(compared, { id: A, filename: 'a.mf4' }, B)).toEqual({ shift: 40, compared: [{ id: A, letter: 'B', filename: 'a.mf4', offset: -40 }, { ...compared[1], offset: 60 }] })
  expect(rebase(compared, { id: A, filename: 'a.mf4' }, 'x')).toEqual({ shift: 0, compared })
})

it('creates computed signals only where the user may', async () => {
  const power = signal('a-P', 'Power', { formula: 'n * 2', inputs: { n: 'a-Speed' } })
  const saved = groups[A]!
  groups[A] = [...saved, group('ap', 'Power', [power], { kind: 'computed' })]
  state().add(power, groups[A]![1]!)
  const s = state()
  leave(A, { ...capture(s, groups[A]!), at: 0, full: null, view: null, probes: s.probes, probeCount: s.probeCount, compared: [], panels: {} })
  const carried = arriving(B)!
  const now = [...groups[B]!, group('bp', 'Power', [signal('b-P', 'Power')], { kind: 'computed' })]
  channels.mockResolvedValue(now)
  expect(await prepare(carried, B, groups[B]!, false)).toBe(groups[B])
  expect(saveComputed).not.toHaveBeenCalled()
  saveComputed.mockResolvedValue({})
  expect(await prepare(carried, B, groups[B]!, true)).toBe(now)
  expect(saveComputed).toHaveBeenCalledExactlyOnceWith(B, { name: 'Power', unit: 'V', formula: 'n * 2', inputs: { n: 'b-Speed' } })
  groups[A] = saved
})

it('steps through the open files, adds and closes them', () => {
  expect(location.hash).toBe(`#/m/${A}`)
  stepFile(-1)
  expect(location.hash).toBe(`#/m/${C}`)
  stepFile(1)
  expect(location.hash).toBe(`#/m/${A}`)
  closeFile(B)
  expect(filesWith(A).map((f) => f.id)).toEqual([A, C])
  closeFile(C)
  expect(filesWith(A)).toEqual([]) // open alone
  addFiles(file(A), [file(A), file(C)], true)
  expect(filesWith(C).map((f) => f.id)).toEqual([A, C])
  expect(location.hash).toBe(`#/m/${C}`)
  queryClient.setQueryData(['me'], { user: { id: 'bob' } })
  expect(filesWith(C)).toEqual([])
})

it('gives every opened file a tab, without the view of another one', () => {
  useOpenFiles.setState({ files: [], linked: true }) // left over from files that were open together
  openFile(file(A))
  expect(location.hash).toBe(`#/m/${A}`)
  openFile(file(B))
  openFile(file(A)) // is there already
  expect(openedFiles().map((f) => f.id)).toEqual([A, B])
  expect(useOpenFiles.getState().linked).toBe(false)
  draw(A, ...ALL)
  expect(change(A, B)).toBeNull()

  // Files that are linked stay so, and another one joins them.
  openTogether([A, B].map(file))
  keepOpen(file(C))
  expect(useOpenFiles.getState()).toMatchObject({ linked: true, files: [{ id: A }, { id: B }, { id: C }] })
  closeDeleted(A, C)
  expect(openedFiles().map((f) => f.id)).toEqual([B])

  for (let i = 0; i < 25; i++) keepOpen(file(`${i}`))
  expect(openedFiles()).toHaveLength(20)
  expect(openedFiles().at(-1)!.id).toBe('24')
})

it('goes to all files when the last tab is closed', () => {
  useOpenFiles.setState({ files: [] })
  openFile(file(A))
  closeFile(A)
  expect(location.hash).toBe('#/')
})

it('opens several files at once, each with its own view, next to those that are open', () => {
  draw(A, ...ALL) // A, B and C are open together
  openInTabs([B, C].map(file))
  expect(location.hash).toBe(`#/m/${B}`)
  expect(useOpenFiles.getState()).toMatchObject({ linked: false, files: [{ id: A }, { id: B }, { id: C }] })
  expect(change(A, B)).toBeNull()

  // The oldest make room, but none of those that were chosen.
  const many = Array.from({ length: 19 }, (_, i) => file(`${i}`))
  openInTabs([file(A), ...many])
  expect(openedFiles().map((f) => f.id)).toEqual([A, ...many.map((f) => f.id)])
  openInTabs([...many, file(B), file(C)]) // more than fit
  expect(openedFiles().map((f) => f.id)).toEqual([...many.map((f) => f.id), B])
})

it('takes the view along to files that are added, only when this is wanted', () => {
  useOpenFiles.setState({ files: [], linked: false })
  addFiles(file(A), [file(B)], false)
  draw(A, ...ALL)
  expect(change(A, B)).toBeNull()
  addFiles(file(B), [file(C)], true)
  expect(useOpenFiles.getState()).toMatchObject({ linked: true, files: [{ id: A }, { id: B }, { id: C }] })
  expect(change(B, C)).not.toBeNull()
})

it('leaves the identifiers of the diagnostics with their recording', () => {
  const panels = (links: string) => parsePanels({ diagnostics: { view: 'dtcs', search: 'P0301', links } })
  const [one, other] = [panels('1-7E0.1-7E8'), panels('1-712.1-77C')]
  expect(withOwnIdentifiers(one, null).diagnostics).toEqual({ ...one.diagnostics, links: '' })
  expect(withOwnIdentifiers(one, { panels: other }).diagnostics).toEqual({ ...one.diagnostics, links: '1-712.1-77C' })
  expect(withOwnIdentifiers({ bottom: 'trace' }, { panels: other })).toEqual({ bottom: 'trace' })
})
