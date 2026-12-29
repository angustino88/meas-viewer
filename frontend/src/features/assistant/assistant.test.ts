import { beforeEach, expect, it, vi } from 'vitest'
import type { Analysis, AnalysisRow, Group, Offer, SignalInfo } from '../../api/types'
import { useEvents } from '../analysis/events'
import { useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { accept, askedFor, canForget, caseOf, conversations, isElsewhere, lookingAt, offerText, readable, stateOf } from './assistant'

vi.mock('../../api/client', () => ({ api: {}, ApiError: Error }))

const signal = (id: string, name: string, value_table: Record<string, string> | null = null) => ({ id, name, unit: '', kind: 'numeric', formula: null, inputs: null, value_table }) as unknown as SignalInfo
const groups = [
  { id: 'g', name: 'Engine', kind: 'decoded', source: 'CAN 1', sample_count: 10, state: 'READY', signals: [signal('a', 'EngineSpeed'), signal('b', 'Engine State', { 0: 'Off', 2: 'Running' })] },
  { id: 'h', name: 'Engine 2', kind: 'decoded', source: 'CAN 2', sample_count: 10, state: 'READY', signals: [signal('c', 'EngineSpeed')] },
] as unknown as Group[]
const formula: Extract<Offer, { kind: 'formula' }> = { kind: 'formula', title: 'Difference of the speeds', formula: 'abs(S1 - S2) * (S3 == 2) + S11', unit: 'rpm', inputs: { S1: 'a', S2: 'c', S3: 'b', S11: 'a' } }
const events: Extract<Offer, { kind: 'events' }> = { kind: 'events', title: 'Running slowly', conditions: [{ signal: 'b', operator: '=', value: 2 }, { signal: 'a', operator: '<=', value: 700 }], match: 'all', least_ns: 5e8 }

beforeEach(() => { useWorkspace.getState().reset(); useLayout.setState({ bottom: 'assistant', computing: null }) })

it('writes formulas with the names of the signals', () => {
  expect(readable(formula, groups)).toEqual({
    name: 'Difference_of_the_speeds', unit: 'rpm', formula: 'abs(EngineSpeed - EngineSpeed_2) * (Engine_State == 2) + EngineSpeed',
    inputs: { EngineSpeed: 'a', EngineSpeed_2: 'c', Engine_State: 'b' },
  })
})

it('tells what an offer does', () => {
  expect(offerText(events, groups)).toBe('Engine State = Running and EngineSpeed ≤ 700 for at least 0.500 s')
  expect(offerText({ kind: 'signals', title: '', signals: ['a', 'x'], start_ns: 1e9, end_ns: 2e9 }, groups)).toBe('EngineSpeed, a signal that is not there any more, 1.000 to 2.000 s')
  expect(offerText({ kind: 'bookmark', title: '', start_ns: 1e9, end_ns: 1e9 }, groups)).toBe('1.000 s')
})

it('does what was offered', () => {
  accept(events, groups)
  expect(useLayout.getState().bottom).toBe('events')
  expect(useEvents.getState().query).toEqual({ conditions: [{ signal_id: 'b', operator: '=', value: 2 }, { signal_id: 'a', operator: '<=', value: 700 }], match: 'all', min_duration_ns: 5e8 })
  accept({ kind: 'signals', title: '', signals: ['a', 'gone'] }, groups)
  expect(Object.keys(useWorkspace.getState().signals)).toEqual(['a'])
  accept(formula, groups)
  expect(useLayout.getState().computing).toMatchObject({ signal: null, draft: { unit: 'rpm' } })
  // A signal that is gone is left empty in the form, and nothing is searched.
  accept({ ...events, conditions: [{ signal: 'gone', operator: '=', value: 2 }] }, groups)
  expect(useEvents.getState()).toMatchObject({ query: null, draft: { conditions: [{ signal: null }] } })
})

it('starts with what the user looks at', () => {
  expect(lookingAt()).toEqual({ signals: [] })
  const { addMany, setDuration, rescale } = useWorkspace.getState()
  setDuration(10e9)
  addMany([{ signal: groups[0]!.signals[0]!, group: groups[0]! }, { signal: groups[1]!.signals[0]!, group: groups[1]!, recording: 'other' }])
  expect(lookingAt()).toEqual({ signals: ['a', 'c'] })
  rescale({ view: { start: 0, end: 2.5e9 } })
  expect(lookingAt()).toEqual({ signals: ['a', 'c'], start_ns: 0, end_ns: 2.5e9 })
  useWorkspace.getState().compare({ id: 'other', filename: 'b.mf4', start_time_ns: null, canLog: false, duration: 1e9 }, -3e9)
  expect(lookingAt().beside).toEqual([{ id: 'other', letter: 'B', offset_ns: -3e9 }])
})

const analysis: Analysis = {
  id: 'x', question: 'Why <b>slow</b>?', thread: 'x', begins: '', state: 'done', background: true, paused: false, by: 'Ann', mine: true, created_at: '2026-12-01T10:00:00Z', tags: ['ID.4', '<b>'], where: 'ESP*, <b>', outcome: 'open', case: null, cause: null, code: null, error: null, most_steps: 12, ruled_out: { 1: { by: 'Bob', note: 'The <i>pump</i> is new', at: '2026-12-02T10:00:00Z' } },
  steps: [{ id: 'E1', title: 'Statistics', why: 'To see it', detail: 'EngineSpeed', state: 'done', text: '<script>alert(1)</script>', signals: ['a'], ranges: [], sources: [], recordings: [{ name: 'R1', id: 'm2', filename: 'b&b.blf' }] }],
  result: {
    summary: 'It is "slow".', open: [], offers: [events],
    causes: [{ title: 'Air leak', why: 'The speed drops.', likelihood: 'high', evidence: ['E1'] }, { title: 'Fuel', why: '', likelihood: 'low', evidence: [] }],
    advice: [{ kind: 'test', text: 'Measure the pressure', why: '', evidence: [] }, { kind: 'fix', text: 'Replace the hose', why: '', evidence: [] }],
  },
}

it('starts a case with what was confirmed', () => {
  expect(caseOf(analysis, 0)).toEqual({
    kind: 'case', title: 'Air leak', symptom: 'Why <b>slow</b>?', cause: 'The speed drops.', fix: 'Replace the hose', cause_number: 0, evidence: ['E1'],
    proof: 'Statistics: EngineSpeed', not_it: 'Fuel: The <i>pump</i> is new', // and not who has said it, because the AI reads it
  })
  const search = { conditions: [], match: 'all' as const, least_ns: 0, total: 3 }
  const found = caseOf({ ...analysis, steps: [{ ...analysis.steps[0]!, search }], ruled_out: { 0: { by: 'Bob', note: '', at: '' } } }, 0)
  expect([found.proof, found.not_it]).toEqual(['Statistics: EngineSpeed (found 3 times)', ''])
  const sources = [{ name: 'K1', id: 'k', kind: 'case' as const, title: 'Air leak', page: null, part: 0 }]
  expect(caseOf({ ...analysis, steps: [{ ...analysis.steps[0]!, sources }] }, 0).proof).toBe('') // of another vehicle
  expect(caseOf(analysis, 1).cause).toBe('Fuel') // without a reason, it is at least named
})

it('leaves out a question that says nothing without the one before', () => {
  const begins = 'Why is the DTC 0x910197 set?'
  expect(askedFor({ question: 'continue', begins })).toBe(begins)
  expect(askedFor({ question: 'Which signal has caused it?', begins })).toBe(`${begins}\nWhich signal has caused it?`)
  expect(askedFor({ question: 'Why?', begins: '' })).toBe('Why?')
})

it('puts the questions of a conversation together', () => {
  const row = (id: string, thread: string, more: Partial<AnalysisRow> = {}): AnalysisRow => ({ id, thread, begins: '', question: id, state: 'done', background: true, paused: false, by: 'Ann', mine: true, created_at: '', outcome: 'settled', ...more })
  // From the server, the newest first
  const all = conversations([row('a2', 'a', { outcome: 'open' }), row('b', 'b'), row('a1', 'a', { mine: false })])
  expect(all.map((x) => x.map((y) => y.id))).toEqual([['a1', 'a2'], ['b']])
  expect(all.map(stateOf)).toEqual(['Not confirmed', ''])
  expect(stateOf([row('x', 'x', { outcome: 'confirmed' }), row('y', 'x', { outcome: 'open' })])).toBe('Confirmed')
  expect(stateOf([row('x', 'x', { outcome: 'open' }), row('y', 'x', { state: 'running', outcome: null })])).toBe('Working')
  expect(stateOf([row('x', 'x', { state: 'running', background: false, paused: true })])).toBe('Paused')
  expect(canForget(all[0]!, false).map((x) => x.id)).toEqual(['a2'])
  expect(canForget(all[0]!, true)).toHaveLength(2)
})

it('only asks for the steps of my own questions that the server cannot do alone', () => {
  const running = (background: boolean, mine: boolean) => isElsewhere({ ...analysis, state: 'running', background, mine })
  expect([running(true, true), running(true, false), running(false, false), running(false, true)]).toEqual([true, true, true, false])
  expect([isElsewhere(analysis), isElsewhere(undefined)]).toEqual([false, false])
})
