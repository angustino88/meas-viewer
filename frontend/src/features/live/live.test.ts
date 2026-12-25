import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ApiError } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { Group, SignalInfo } from '../../api/types'
import { useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { follow, startLive, takeControl } from './live'
import { lookNow } from './look'
import { isGuest, leads, resetLive, useLive } from './state'

const server = vi.hoisted(() => ({ joinLive: vi.fn(), syncLive: vi.fn(), leadLive: vi.fn(), leaveLive: vi.fn(async () => {}), channels: vi.fn() }))
const session = vi.hoisted(() => ({ flushSession: vi.fn(async () => {}), keepSession: vi.fn() }))
const reload = vi.hoisted(() => ({ reloadGroups: vi.fn(async () => {}), forgetResults: vi.fn(async () => {}), reloadBookmarks: vi.fn(async () => {}) }))
vi.mock('../../api/client', () => ({ api: server, ApiError: class extends Error { constructor(public status: number, message: string) { super(message) } } }))
vi.mock('../workspace/session', () => session)
vi.mock('../workspace/groups', async (original) => ({ ...await original<object>(), reloadGroups: reload.reloadGroups, forgetResults: reload.forgetResults }))
vi.mock('../analysis/bookmarks', async (original) => ({ ...await original<object>(), reloadBookmarks: reload.reloadBookmarks }))

const ID = 'a'.repeat(32)
const ANN = 'b'.repeat(32)
const signal = (id: string, name: string) => ({ id, name, unit: 'V', kind: 'numeric', discrete: false, value_table: null, formula: null, inputs: null }) as unknown as SignalInfo
const groups = [{ id: 'g1', name: 'Engine', kind: 'native', source: '', sample_count: 10, state: 'READY', signals: [signal('a', 'Speed'), signal('b', 'Torque')] }] as unknown as Group[]
const state = () => useWorkspace.getState()

/** What the server knows. */
let there: { leader: string | null; seq: number; state: unknown; signals: string }
const answer = (client: string, known = 0) => ({
  leader: there.leader, seq: there.seq, state: known === there.seq ? null : there.state, bookmarks: '', signals: there.signals,
  people: [{ client: ANN, name: 'Ann', following: true, pointer_ns: null }, { client, name: 'Bob', following: true, pointer_ns: null }],
})
/** Ann shows these times. */
const annShows = (start: number, end: number) => { there.seq += 1; there.state = JSON.parse(JSON.stringify({ ...lookNow(groups), time: { view: { start, end }, probes: null, probeCount: 0, activeProbe: 'p1' } })) }
const wait = (ms = 600) => vi.advanceTimersByTimeAsync(ms)
const act = (type = 'pointerdown') => dispatchEvent(new Event(type))
const lastAsked = () => server.syncLive.mock.lastCall![1]

let stop: () => void
beforeEach(() => {
  vi.useFakeTimers()
  const page = new EventTarget()
  for (const x of ['addEventListener', 'removeEventListener', 'dispatchEvent'] as const) vi.stubGlobal(x, page[x].bind(page))
  vi.stubGlobal('localStorage', { getItem: () => null, setItem: () => {}, removeItem: () => {} })
  vi.stubGlobal('location', { hash: `#/m/${ID}/live`, replace: vi.fn() })
  vi.clearAllMocks()
  resetLive()
  useLayout.setState({ notice: null, toast: null })
  queryClient.setQueryData(['channels', ID], groups)
  state().reset()
  state().setDuration(1000)
  state().add(groups[0]!.signals[0]!, groups[0]!)
  there = { leader: ANN, seq: 1, state: null, signals: '' }
  annShows(100, 200)
  server.joinLive.mockImplementation(async (_: string, client: string, look: unknown) => { if (!there.leader) Object.assign(there, { leader: client, state: look }); return answer(client) })
  server.syncLive.mockImplementation(async (_: string, x: { client: string; known: number }) => answer(x.client, x.known))
  server.leadLive.mockImplementation(async (_: string, client: string, look: unknown) => { Object.assign(there, { leader: client, seq: there.seq + 1, state: look }); return answer(client) })
  stop = startLive(ID)
})
afterEach(async () => { stop(); await wait(); vi.useRealTimers() })

it('shows what the one with control shows, and remembers the own view', async () => {
  await wait(10)
  expect(state().view).toEqual({ start: 100, end: 200 })
  expect(session.flushSession).toHaveBeenCalled()
  expect(useLive.getState().before).toMatchObject({ recording: ID, look: { time: { view: null } } })
  expect(isGuest()).toBe(true)
  annShows(300, 500)
  await wait()
  expect(state().view).toEqual({ start: 300, end: 500 })
  expect(lastAsked()).not.toHaveProperty('state')
})

it('lets somebody look around alone and come back', async () => {
  await wait(10)
  act()
  useWorkspace.setState({ view: { start: 0, end: 50 } })
  await wait()
  expect(useLive.getState().following).toBe(false)
  annShows(300, 500)
  await wait()
  expect(state().view).toEqual({ start: 0, end: 50 })
  expect(lastAsked()).toMatchObject({ following: false })
  follow()
  await wait(10)
  expect(state().view).toEqual({ start: 300, end: 500 })
  expect(useLive.getState().following).toBe(true)
  await wait()
  expect(useLive.getState().following).toBe(true)
})

it('does not take a change that the tool makes itself for one of this person', async () => {
  await wait(10)
  useWorkspace.setState({ show: 'color' })
  await wait()
  expect(useLive.getState().following).toBe(true)
})

it('sends what it shows when it has control, but only when something has changed', async () => {
  await wait(10)
  takeControl()
  await wait(10)
  expect(leads()).toBe(true)
  expect(isGuest()).toBe(false)
  expect(session.keepSession).toHaveBeenCalled()
  await wait()
  expect(lastAsked()).not.toHaveProperty('state')
  useWorkspace.setState({ view: { start: 7, end: 70 } })
  await wait()
  expect(lastAsked()).toMatchObject({ state: { time: { view: { start: 7, end: 70 } } } })
  await wait()
  expect(lastAsked()).not.toHaveProperty('state')
})

it('follows when somebody else takes control', async () => {
  await wait(10)
  takeControl()
  await wait()
  there.leader = ANN
  annShows(600, 700)
  await wait()
  expect(leads()).toBe(false)
  expect(state().view).toEqual({ start: 600, end: 700 })
  expect(useLayout.getState().toast).toBe('Ann has control now')
})

it('tells the one who has started the session that somebody else has control now', async () => {
  there.leader = null
  await wait(10)
  expect(leads()).toBe(true)
  expect(useLive.getState().before).toBeNull()
  there.leader = ANN
  annShows(600, 700)
  await wait()
  expect(useLayout.getState().toast).toBe('Ann has control now')
  expect(useLive.getState().before).toMatchObject({ look: { time: { view: null } } })
})

it('reads new signals before it shows them', async () => {
  await wait(10)
  reload.reloadGroups.mockClear()
  await wait()
  expect(reload.reloadGroups).not.toHaveBeenCalled()
  there.signals = 'new'
  reload.reloadGroups.mockImplementationOnce(async () => { expect(state().view).toEqual({ start: 100, end: 200 }) })
  annShows(1, 150)
  await wait()
  expect(reload.reloadGroups).toHaveBeenCalledOnce()
  expect(state().view).toEqual({ start: 1, end: 150 })
})

it('goes on when the connection is back, and leaves when there is no access any more', async () => {
  await wait(10)
  server.syncLive.mockRejectedValueOnce(new ApiError(0, 'offline'))
  await wait()
  expect(useLive.getState().connected).toBe(false)
  await wait(2000)
  expect(useLive.getState().connected).toBe(true)
  server.syncLive.mockRejectedValueOnce(new ApiError(404, 'The live session has ended.'))
  await wait()
  expect(location.replace).toHaveBeenCalledWith(`#/m/${ID}`)
  expect(useLayout.getState().notice).toBe('The live session has ended.')
})

it('says goodbye to the server and keeps the own view for later', async () => {
  await wait(10)
  const { client } = useLive.getState()
  stop()
  await wait(10)
  expect(server.leaveLive).toHaveBeenCalledWith(ID, client)
  expect(useLive.getState()).toMatchObject({ recording: null, before: { recording: ID } })
  const asked = server.syncLive.mock.calls.length
  await wait(5000)
  expect(server.syncLive.mock.calls).toHaveLength(asked)
})
