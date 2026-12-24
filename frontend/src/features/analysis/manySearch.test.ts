import { beforeEach, expect, it, vi } from 'vitest'
import { api, ApiError } from '../../api/client'
import type { Group, HitList, Match, MatchedSignal, Measurement, SignalInfo } from '../../api/types'
import { useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { newCondition, resetEvents, useEvents } from './events'
import {
  answerAll, arrive, askedSignals, asksOf, describe, hitsCsv, notesOf, nothing, openHit, parseSaved, type Question, questionFrom, readHits, recordingsCsv, setOpened, startSearch, stopSearch,
  toSaved, translate, useSearch,
} from './manySearch'

const S = 1e9
const signal = (id: string, name: string, unit = '', value_table: SignalInfo['value_table'] = null) => ({ id, name, unit, value_table, kind: 'numeric' }) as unknown as SignalInfo
const group = (name: string, signals: SignalInfo[]) => ({ id: name, name, source: 'CAN 1', sample_count: 9, signals }) as unknown as Group
const speed = signal('s1', 'Speed', 'km/h')
const brake = signal('b1', 'Brake', '', { 0: 'Released', 1: 'Pressed' })
const gear = signal('g1', 'Gear')
const groups = [group('Motion', [speed, brake, gear])]
const draft = {
  conditions: [{ ...newCondition(speed), operator: '>' as const, value: '80' }, { ...newCondition(brake), operator: '=' as const, value: '1' }], match: 'all' as const, least: '0.5',
}
const wanted = (name: string) => ({ name, group: 'Motion', source: 'CAN 1', unit: '', texts: null })
const question = questionFrom(draft, groups, [wanted('Gear')], 20) as Question

const other = (id: string, name: string, more: Partial<MatchedSignal> = {}): MatchedSignal =>
  ({ id, name, group: 'Stat', source: 'CAN 1', unit: '', value_table: null, factor: 1, offset: 0, states: {}, note: null, ...more })
const mph = other('s2', 'VehSpd', { unit: 'mph', factor: 1.609344 })
const german = other('b2', 'Bremse', { value_table: { 1: 'Frei', 2: 'Betaetigt' }, states: { Pressed: { value: 2, text: 'Betaetigt' } } })
const is = (x: MatchedSignal): Match => ({ status: 'found', how: 'link', signal: x })
const none: Match = { status: 'none', reason: 'Gear was not found.' }
const hits: HitList = {
  status: 'ready', duration_ns: 100 * S, total: 3, total_ns: 6 * S, longest_ns: 4 * S, events: [{ start_ns: 10 * S, end_ns: 14 * S }],
  values: [
    { id: 's2', value_table: null, min: 0, max: 100, mean: 50, at: [60], lows: [50], highs: [null] },
    { id: 'b2', value_table: german.value_table, min: 1, max: 2, mean: 1.5, at: [2], lows: [2], highs: [2] },
  ],
}
const recording = (id: string) => ({ id, filename: `${id}.blf`, format: 'blf', start_time_ns: '1766000000000000000' }) as Measurement

beforeEach(() => {
  vi.restoreAllMocks()
  stopSearch()
  useSearch.setState(nothing, true)
  resetEvents()
  setOpened(null)
  useWorkspace.getState().reset()
})

it('describes the search without the IDs of one recording', () => {
  expect(question.signals.map((s) => s.name)).toEqual(['Speed', 'Brake', 'Gear'])
  expect(question.conditions).toEqual([{ signal: 0, operator: '>', value: 80 }, { signal: 1, operator: '=', value: 1 }])
  expect(question.also).toEqual([2])
  expect(describe(question)).toBe('Speed > 80 km/h and Brake = Pressed, for at least 0.5 s')
  expect(askedSignals(question).map((s) => s.states)).toEqual([{}, { Pressed: 1 }, {}])
  expect(questionFrom({ ...draft, conditions: [newCondition()] }, groups, [], 20)).toMatch('Choose a signal')
})

it('writes the conditions in the units and numbers of the other recording', () => {
  const query = translate(question, [is(mph), is(german), none])
  if (typeof query === 'string') throw new Error(query)
  expect(query.conditions[0]!.value).toBeCloseTo(49.7097)
  expect(query.conditions[1]).toEqual({ signal_id: 'b2', operator: '=', value: 2 })
  expect(query.min_duration_ns).toBe(0.5 * S)
  expect(translate(question, [is(mph), null, none])).toBe('No signal was chosen for Brake.')
  expect(translate(question, [{ status: 'none', reason: 'Speed was not found.' }, is(german), none])).toBe('Speed was not found.')
  const unknown = other('b2', 'Bremse', { states: { Pressed: { value: null, text: null } } })
  expect(translate(question, [is(mph), is(unknown), none])).toMatch('nothing that means “Pressed”')
})

it('searches with a name pattern as it is, and names the signals that were found', async () => {
  const faults = { ...draft, conditions: [{ ...newCondition(), pattern: '*_Status', operator: '=' as const, value: 'Failed' }] }
  const q = questionFrom(faults, groups, [], 20) as Question
  expect(q).toMatchObject({ signals: [], conditions: [{ signal: null, pattern: '*_Status', text: 'Failed' }] })
  expect(describe(q)).toBe('any *_Status = Failed, for at least 0.5 s')
  const checked = [{ name: 'ABS_Status', times: 1, problem: null }, { name: 'EPS_Status', times: 0, problem: null }, { name: 'Door_Status', times: 0, problem: 'has no state “Failed”.' }]
  vi.spyOn(api, 'match').mockResolvedValue({ status: 'ready', signals: [] })
  const search = vi.spyOn(api, 'hits').mockResolvedValue({ ...hits, values: [], events: [{ start_ns: S, end_ns: 2 * S, signals: [0], more: 0 }], checked } as unknown as HitList)
  await startSearch(q, [recording('x')])
  expect(search.mock.calls[0]![1]).toMatchObject({ conditions: [{ pattern: '*_Status', operator: '=', text: 'Failed' }], values: [] })
  const { rows } = useSearch.getState()
  expect(rows[0]).toMatchObject({ state: 'done', failing: ['ABS_Status'], named: [['ABS_Status']], hits: [{ start_ns: S, end_ns: 2 * S }] })
  expect(notesOf(rows[0]!)).toBe('1 of 3 signals could not be checked')
  expect(hitsCsv(q, rows)).toMatch('ABS_Status')
  expect(recordingsCsv(q, rows)).toMatch('ABS_Status')
  setOpened('x', () => groups)
  openHit(rows[0]!, 0)
  expect(useEvents.getState().query).toEqual({ conditions: [{ pattern: '*_Status', operator: '=', value: 0, text: 'Failed' }], match: 'all', min_duration_ns: 0.5 * S })
})

it('shows the values in the units of the question', () => {
  const [v, b, g] = readHits(question, [is(mph), is(german), none], hits).values!
  expect(v!.max).toBeCloseTo(160.9344)
  expect(v!.at[0]).toBeCloseTo(96.56064)
  expect(v!.highs).toEqual([null])
  expect(v!.as).toBe('Speed is VehSpd (mph)')
  expect(b).toMatchObject({ states: true, at: ['Betaetigt'] })
  expect(g).toMatchObject({ problem: 'Gear was not found.', at: [] })
})

it('takes a signal with a text for only one number as a number', () => {
  const table = { 255: 'Not available' }
  const list: HitList = { ...hits, values: [{ id: 's2', value_table: table, min: 0, max: 255, mean: 50, at: [255, 100], lows: [], highs: [] }] }
  const [v] = readHits(question, [is({ ...mph, value_table: table }), null, null], list).values!
  expect(v!.states).toBe(false)
  expect(v!.at[0]).toBe('Not available')
  expect(v!.at[1]).toBeCloseTo(160.9344)
})

it('asks once for all recordings with the same names, and then goes on', async () => {
  const known = new Set<string>()
  const ask: Match[] = [{ status: 'question', suggestions: [mph], likely: true }, is(german), none]
  vi.spyOn(api, 'match').mockImplementation(async (id) => {
    if (id === 'gone') throw new ApiError(404, 'This measurement does not exist or was deleted.')
    return { status: 'ready', signals: id === 'same' || known.has('VehSpd') ? [is(mph), is(german), none] : ask }
  })
  const search = vi.spyOn(api, 'hits').mockResolvedValue(hits)
  const link = vi.spyOn(api, 'saveSignalLink').mockImplementation(async (x) => { known.add(x.other_name); return { ...x, id: '1' } })
  await startSearch(question, ['same', 'x', 'y', 'gone'].map(recording))
  const now = () => useSearch.getState()
  expect(now().rows.map((r) => r.state)).toEqual(['done', 'asking', 'asking', 'problem'])
  expect(now().rows[3]!.problem).toMatch('does not exist')
  expect(now()).toMatchObject({ view: 'questions', busy: false, selected: 'same' })
  const asks = asksOf(now().rows)
  expect(asks).toHaveLength(1)
  expect(asks[0]!.rows.map((r) => r.id)).toEqual(['x', 'y'])

  await answerAll([{ ask: asks[0]!, answer: { name: 'VehSpd', group: 'Stat', source: 'CAN 1', states: {} } }])
  expect(link).toHaveBeenCalledWith(expect.objectContaining({ name: 'Speed', group: 'Motion', other_name: 'VehSpd', other_source: 'CAN 1' }))
  expect(now().rows.map((r) => r.state)).toEqual(['done', 'done', 'done', 'problem'])
  expect(search).toHaveBeenCalledTimes(3) // the first one is not searched again
  expect(search.mock.calls[0]![1]).toMatchObject({ values: ['s2', 'b2'], most: 20 })
})

it('says why a recording is not searched when a signal of the conditions is left out', async () => {
  vi.spyOn(api, 'match').mockResolvedValue({ status: 'ready', signals: [{ status: 'question', suggestions: [] }, is(german), none] })
  const search = vi.spyOn(api, 'hits')
  await startSearch(question, [recording('x')])
  await answerAll([{ ask: asksOf(useSearch.getState().rows)[0]!, answer: null }])
  const [row] = useSearch.getState().rows
  expect(row).toMatchObject({ state: 'problem', problem: 'No signal was chosen for Speed.' })
  expect(search).not.toHaveBeenCalled()
  expect(useSearch.getState().view).toBe('results')
})

it('keeps what was found when it is stopped', async () => {
  vi.spyOn(api, 'match').mockImplementation((id, _signals, abort) => (id === 'fast'
    ? Promise.resolve({ status: 'ready', signals: [is(mph), is(german), none] })
    : new Promise((_, reject) => abort!.addEventListener('abort', () => reject(abort!.reason as Error)))))
  vi.spyOn(api, 'hits').mockResolvedValue(hits)
  const running = startSearch(question, [recording('fast'), recording('slow')])
  await vi.waitFor(() => expect(useSearch.getState().rows[0]!.state).toBe('done'))
  stopSearch()
  await running
  expect(useSearch.getState()).toMatchObject({ busy: false })
  expect(useSearch.getState().rows[1]).toMatchObject({ state: 'problem', problem: 'Not searched, because you stopped.' })
})

const done = (id: string) => ({
  id, filename: `${id}.blf`, start_time_ns: '1766000000000000000', canLog: true, matches: [is(mph), is(german), none], query: translate(question, [is(mph), is(german), none]) as never,
  problem: undefined, ...readHits(question, [is(mph), is(german), none], hits),
}) as ReturnType<typeof useSearch.getState>['rows'][number]

it('opens a hit with its signals, both probes and the same search in Events', () => {
  const there = [group('Stat', [signal('s2', 'VehSpd', 'mph'), signal('b2', 'Bremse', '', german.value_table)])]
  useSearch.setState({ question, rows: [done('x')], open: true })
  useLayout.setState({ bottom: null })
  setOpened('x', () => there)
  openHit(done('x'), 0)
  const { probes, signals } = useWorkspace.getState()
  expect(probes).toEqual({ p1: 10 * S, p2: 14 * S })
  expect(Object.keys(signals)).toEqual(['s2', 'b2'])
  expect(useLayout.getState().bottom).toBe('events')
  expect(useEvents.getState().query!.conditions[1]).toEqual({ signal_id: 'b2', operator: '=', value: 2 })
  expect(useEvents.getState().draft.least).toBe('0.5')
  expect(useSearch.getState().open).toBe(false)
})

it('does not move a recording that is opened in another way', () => {
  vi.stubGlobal('location', { hash: '' })
  openHit(done('x'), 0)
  expect(location.hash).toBe('#/m/x')
  arrive('y', [])
  arrive('x', [])
  expect(useWorkspace.getState().probes).toBeNull()
  vi.unstubAllGlobals()
})

it('writes every recording into the table, also without a result', () => {
  const lost = { ...done('lost'), state: 'problem' as const, problem: 'No DBC file is attached to this recording.', hits: [], values: [], total: 0, duration_ns: null }
  const lines = recordingsCsv(question, [done('x'), lost]).replace('\uFEFF', '').trim().split('\r\n')
  expect(lines[0]).toBe('Recording,Recorded,Length (s),Hits,In total (s),Longest (s),Speed (km/h) min,Speed (km/h) mean,Speed (km/h) max,Gear min,Gear mean,Gear max,Note')
  expect(lines[1]).toBe('x.blf,2025-12-17 19:33:20,100.000000,3,6.000000,4.000000,0,80.4672,160.9344,,,,Speed is VehSpd (mph). Brake is Bremse. Gear was not found')
  expect(lines[2]).toBe('lost.blf,2025-12-17 19:33:20,,,,,,,,,,,No DBC file is attached to this recording')
  const [, hit] = hitsCsv(question, [done('x'), lost]).trim().split('\r\n')
  expect(hit).toBe('x.blf,1,10.000000,14.000000,4.000000,96.56064,80.4672,,Betaetigt,,,,,')
  expect(notesOf(lost)).toBe('No DBC file is attached to this recording')
})

it('saves a search with its results, and refuses what it does not know', () => {
  const saved: unknown = JSON.parse(JSON.stringify(toSaved({ question, rows: [done('x')], at: '2026-12-23T00:00:00Z' })))
  const again = parseSaved(saved)!
  expect(again.question).toEqual(question)
  expect(again.rows[0]).toMatchObject({ id: 'x', total: 3, hits: hits.events })
  expect(parseSaved({ ...(saved as object), version: 2 })).toBeNull()
  expect(parseSaved(null)).toBeNull()
})
