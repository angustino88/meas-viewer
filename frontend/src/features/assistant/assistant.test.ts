import { beforeEach, expect, it, vi } from 'vitest'
import type { Analysis, Group, Offer, SignalInfo } from '../../api/types'
import { useEvents } from '../analysis/events'
import { useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { accept, caseOf, lookingAt, offerText, readable } from './assistant'
import { reportName, reportPage } from './report'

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
  expect(lookingAt()).toEqual({ signals: ['a'] })
  rescale({ view: { start: 0, end: 2.5e9 } })
  expect(lookingAt()).toEqual({ signals: ['a'], start_ns: 0, end_ns: 2.5e9 })
})

const analysis: Analysis = {
  id: 'x', question: 'Why <b>slow</b>?', state: 'done', by: 'Ann', mine: true, created_at: '2026-12-01T10:00:00Z', tags: ['ID.4', '<b>'], where: 'ESP*, <b>', outcome: 'open', case: null, cause: null, error: null, most_steps: 12, ruled_out: { 1: { by: 'Bob', note: 'The <i>pump</i> is new', at: '2026-12-02T10:00:00Z' } },
  steps: [{ id: 'E1', title: 'Statistics', why: 'To see it', detail: 'EngineSpeed', state: 'done', text: '<script>alert(1)</script>', signals: ['a'], ranges: [], sources: [], recordings: [{ name: 'R1', id: 'm2', filename: 'b&b.blf' }] }],
  result: {
    summary: 'It is "slow".', open: [], offers: [events],
    causes: [{ title: 'Air leak', why: 'The speed drops.', likelihood: 'high', evidence: ['E1'] }, { title: 'Fuel', why: '', likelihood: 'low', evidence: [] }],
    advice: [{ kind: 'test', text: 'Measure the pressure', why: '', evidence: [] }, { kind: 'fix', text: 'Replace the hose', why: '', evidence: [] }],
  },
}

it('makes a page of the report in which no text is code', () => {
  const page = reportPage(analysis, 'a<i>.blf', groups)
  expect(page).not.toMatch(/<script|<b>slow|<i>/)
  for (const text of ['&lt;script&gt;', 'a&lt;i&gt;.blf', 'R1: b&amp;b.blf', 'Air leak <span class="muted">(likely)</span>', 'href="#E1"', 'No evidence in this recording.', 'Search events: Engine State = Running']) expect(page).toContain(text)
  expect(page.indexOf('Replace the hose')).toBeLessThan(page.indexOf('Further tests'))
  expect(page).toContain('Knowledge for ID.4, &lt;b&gt;')
  expect(page).toContain('Look only in ESP*, &lt;b&gt;')
  expect(reportPage({ ...analysis, where: '' }, 'a.blf', groups)).not.toContain('Look only in')
  expect(page).toContain('Fuel <span class="muted">(ruled out)</span></h3><p class="lines">Not it, says Bob: The &lt;i&gt;pump&lt;/i&gt; is new</p>')
  expect(page).not.toContain('What is still open')
  expect(reportPage({ ...analysis, result: null }, 'a.blf', groups)).toContain('What the assistant has done')
  expect(reportName('drive.1.blf', 'Why does it  stall? Ü!')).toBe('drive.1_why_does_it_stall_ü.html')
  expect(reportName('drive.blf', '???')).toBe('drive_report.html')
})

it('starts a case with what was confirmed', () => {
  expect(caseOf(analysis, 0)).toEqual({
    kind: 'case', title: 'Air leak', symptom: 'Why <b>slow</b>?', cause: 'Air leak\nThe speed drops.', fix: 'Replace the hose', cause_number: 0,
    proof: 'Statistics: EngineSpeed', not_it: 'Fuel: The <i>pump</i> is new', // and not who has said it, because the AI reads it
  })
  const search = { conditions: [], match: 'all' as const, least_ns: 0, total: 3 }
  const found = caseOf({ ...analysis, steps: [{ ...analysis.steps[0]!, search }], ruled_out: { 0: { by: 'Bob', note: '', at: '' } } }, 0)
  expect([found.proof, found.not_it]).toEqual(['Statistics: EngineSpeed (found 3 times)', ''])
  const sources = [{ name: 'K1', id: 'k', kind: 'case' as const, title: 'Air leak', page: null, part: 0 }]
  expect(caseOf({ ...analysis, steps: [{ ...analysis.steps[0]!, sources }] }, 0).proof).toBe('') // of another vehicle
})
