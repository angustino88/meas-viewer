import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ApiError } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { Group, LivePointer, SignalInfo } from '../../api/types'
import { useHover } from '../graph/hover'
import { changePlace, useTracePlace } from '../trace/state'
import { useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { answerTo, callAll, follow, leaveLive, stay, stopAsking, takeControl } from './engine'
import { startLive } from './live'
import { lookNow } from './look'
import { isGuest, isLed, leads, points, resetLive, useLive, withoutSession } from './state'

const server = vi.hoisted(() => ({ joinLive: vi.fn(), syncLive: vi.fn(), leadLive: vi.fn(), stopAskingLive: vi.fn(), answerLive: vi.fn(), callLive: vi.fn(), leaveLive: vi.fn(async () => {}), channels: vi.fn() }))
const session = vi.hoisted(() => ({ flushSession: vi.fn(async () => {}), keepSession: vi.fn() }))
const reload = vi.hoisted(() => ({ reloadGroups: vi.fn(async () => {}), forgetResults: vi.fn(async () => {}), reloadBookmarks: vi.fn(async () => {}) }))
vi.mock('../../api/client', () => ({ api: server, ApiError: class extends Error { constructor(public status: number, message: string) { super(message) } } }))
vi.mock('../workspace/session', () => session)
vi.mock('../workspace/groups', async (original) => ({ ...await original<object>(), reloadGroups: reload.reloadGroups, forgetResults: reload.forgetResults }))
vi.mock('../analysis/bookmarks', async (original) => ({ ...await original<object>(), reloadBookmarks: reload.reloadBookmarks }))

const ID = 'a'.repeat(32)
const ROOM = `measurements/${ID}`
const ANN = 'b'.repeat(32)
const signal = (id: string, name: string) => ({ id, name, unit: 'V', kind: 'numeric', discrete: false, value_table: null, formula: null, inputs: null }) as unknown as SignalInfo
const groups = [{ id: 'g1', name: 'Engine', kind: 'native', source: '', sample_count: 10, state: 'READY', signals: [signal('a', 'Speed'), signal('b', 'Torque')] }] as unknown as Group[]
const state = () => useWorkspace.getState()

/** What the server knows. */
let there: { leader: string | null; seq: number; state: unknown; signals: string; mark: LivePointer | null; called: number; asks: boolean; people: string[] }
const answer = (client: string, known = 0) => ({
  leader: there.leader, seq: there.seq, state: known === there.seq ? null : there.state, called: there.called, changes: { bookmarks: '', signals: there.signals },
  people: [
    { client: ANN, name: 'Ann', following: true, pointer: null, mark: there.mark, asks: false, may_take: false }, { client, name: 'Bob', following: true, pointer: null, mark: null, asks: there.asks, may_take: false },
    ...there.people.map((name) => ({ client: name, name, following: true, pointer: null, mark: null, asks: false, may_take: false })),
  ],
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
  there = { leader: ANN, seq: 1, state: null, signals: '', mark: null, called: 0, asks: false, people: [] }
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
  expect(useLive.getState().before).toMatchObject({ room: ROOM, look: { time: { view: null } } })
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

/** A click over the graph, or somewhere else. */
const click = (altKey: boolean, graph = true) => {
  const event = Object.assign(new Event('click', { cancelable: true }), { altKey })
  Object.defineProperty(event, 'target', { value: { closest: () => (graph ? {} : null) } })
  dispatchEvent(event)
  return event.defaultPrevented
}

it('shows the others a place for some seconds with Alt+click', async () => {
  await wait(10)
  useHover.setState({ at: null, id: 'a' }) // at the signal in the legend
  const asked = server.syncLive.mock.calls.length
  expect(click(false)).toBe(false)
  expect(click(true, false)).toBe(false)
  expect(useLive.getState().mark).toBeNull()
  expect(click(true)).toBe(true)
  await wait(10)
  expect(server.syncLive.mock.calls.length).toBe(asked + 1) // at once
  expect(lastAsked()).toMatchObject({ mark: { t: null, lane: 'a', signal: 'a' }, following: true })
  await wait(7000)
  expect(lastAsked()).toMatchObject({ mark: null, pointer: { signal: 'a' } })
  useHover.setState({ id: null })
  await wait()
  expect(lastAsked()).toMatchObject({ pointer: null })
})

it('tells who works alone about a mark, only once', async () => {
  await wait(10)
  there.mark = { t: 2e9, y: 0.5, lane: 'a', signal: 'a', row: null }
  await wait()
  expect(useLayout.getState().toast).toBeNull()
  act()
  useWorkspace.setState({ view: { start: 0, end: 200 } })
  await wait()
  there.mark = { t: 3e9, y: 0.5, lane: 'a', signal: 'a', row: null }
  await wait()
  expect(useLayout.getState().toast).toBe('Ann shows Speed at 3.000 s')
  useLayout.setState({ toast: null })
  await wait()
  expect(useLayout.getState().toast).toBeNull()
})

it('goes to the same rows of the trace, and lets this person scroll away', async () => {
  await wait(10)
  changePlace({ middle: 700, selected: { row: 705, frame: 9000 }, open: [9000] })
  const place = useTracePlace.getState().place
  annShows(300, 500)
  changePlace({ middle: 3, selected: null, open: [] }) // as if it had never been there
  await wait()
  expect(useTracePlace.getState()).toEqual({ place, wanted: place })
  expect(isLed()).toBe(true)
  act('wheel')
  changePlace({ middle: 900 })
  await wait()
  expect(useLive.getState().following).toBe(false)
  expect(isLed()).toBe(false)
  follow()
  await wait(10)
  expect(useTracePlace.getState().place.middle).toBe(700)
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
  server.syncLive.mockRejectedValueOnce(new ApiError(404, 'The session has ended.'))
  await wait()
  expect(location.replace).toHaveBeenCalledWith(`#/m/${ID}`)
  expect(useLayout.getState().notice).toBe('The session has ended.')
})

it('says goodbye to the server and keeps the own view for later', async () => {
  await wait(10)
  const { client } = useLive.getState()
  stop()
  await wait(10)
  expect(server.leaveLive).toHaveBeenCalledWith(ROOM, client)
  expect(useLive.getState()).toMatchObject({ room: null, before: { room: ROOM } })
  const asked = server.syncLive.mock.calls.length
  await wait(5000)
  expect(server.syncLive.mock.calls).toHaveLength(asked)
})

it('asks for control first, and shows its own view when it gets it', async () => {
  await wait(10)
  server.leadLive.mockImplementation(async (_: string, client: string) => { there.asks = true; return answer(client) })
  takeControl()
  await wait(10)
  expect(leads()).toBe(false)
  expect(useLive.getState().people.find((p) => p.name === 'Bob')?.asks).toBe(true)
  annShows(300, 500)
  await wait()
  expect(state().view).toEqual({ start: 300, end: 500 }) // it goes on following meanwhile
  Object.assign(there, { leader: useLive.getState().client, asks: false })
  session.keepSession.mockClear()
  await wait()
  expect(leads()).toBe(true)
  expect(useLayout.getState().toast).toBe('You have control now')
  expect(session.keepSession).toHaveBeenCalled()
  useWorkspace.setState({ view: { start: 7, end: 70 } })
  await wait()
  expect(lastAsked()).toMatchObject({ state: { time: { view: { start: 7, end: 70 } } } })
})

it('gives control to somebody, and calls the others', async () => {
  there.leader = null
  await wait(10)
  server.callLive.mockImplementation(async (_: string, client: string) => { there.called = 5; return answer(client) })
  callAll()
  await wait(10)
  expect(useLive.getState().called).toBe(false) // not for the one who calls
  server.answerLive.mockImplementation(async (_: string, client: string, to: string) => { there.leader = to; return answer(client) })
  answerTo(ANN, true)
  await wait(10)
  expect(server.answerLive).toHaveBeenCalledWith(ROOM, useLive.getState().client, ANN, true)
  expect(leads()).toBe(false)
  expect(session.flushSession).toHaveBeenCalled()
  server.answerLive.mockRejectedValueOnce(new ApiError(409, 'Somebody else has control now.'))
  answerTo(ANN, true)
  await wait()
  expect(useLayout.getState().toast).toBe('Somebody else has control now.')
  expect(location.replace).not.toHaveBeenCalled()
})

it('asks who works alone to look, until he or she has decided', async () => {
  await wait(10)
  there.called = 1
  await wait()
  expect(useLive.getState().called).toBe(false) // sees it already
  act()
  useWorkspace.setState({ view: { start: 0, end: 50 } })
  await wait()
  expect(useLive.getState()).toMatchObject({ following: false, called: false })
  there.called = 2
  await wait(1200)
  expect(useLive.getState().called).toBe(true)
  stay()
  await wait()
  expect(useLive.getState()).toMatchObject({ following: false, called: false })
  there.called = 3
  await wait()
  follow()
  await wait(10)
  expect(useLive.getState()).toMatchObject({ following: true, called: false })
})

it('says who comes and who leaves', async () => {
  await wait(10)
  expect(useLayout.getState().toast).toBeNull() // those who were there before
  there.people = ['Cem', 'Dana']
  await wait()
  expect(useLayout.getState().toast).toBe('Cem, Dana have joined')
  there.people = ['Dana']
  await wait()
  expect(useLayout.getState().toast).toBe('Cem has left')
})

it('leaves to the same page without the session', () => {
  leaveLive()
  expect(location.replace).toHaveBeenCalledWith(`#/m/${ID}`)
  expect(withoutSession('#/databases?file=a&with=b&joined=&session=c')).toBe('#/databases?file=a&with=b&joined=')
})

it('draws only the pointers that help', () => {
  const at = (client: string, following: boolean) => points({ client, following, name: '', pointer: null, mark: null, asks: false, may_take: false }, { client: 'me', leader: 'ann' })
  expect([at('me', true), at('ann', false), at('bob', true), at('cem', false)]).toEqual([false, true, true, false])
})

it('says when somebody keeps control, but not when nobody asks any more', async () => {
  await wait(10)
  server.leadLive.mockImplementation(async (_: string, client: string) => { there.asks = true; return answer(client) })
  takeControl()
  await wait(10)
  there.asks = false
  await wait()
  expect(useLayout.getState().toast).toBe('Ann keeps control for now')
  useLayout.setState({ toast: null })
  takeControl()
  await wait(10)
  server.stopAskingLive.mockImplementation(async (_: string, client: string) => { there.asks = false; return answer(client) })
  stopAsking()
  await wait()
  expect(useLayout.getState().toast).toBeNull()
})
