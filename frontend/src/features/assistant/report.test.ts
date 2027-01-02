import { beforeEach, expect, it, vi } from 'vitest'
import type { Analysis, AnalysisStep, Group, KeptAnalysis, SeriesData, SignalInfo } from '../../api/types'
import { curvesOf, drawn, marksOf, plan } from './curves'
import { type About, reportName, reportPage } from './report'
import { partsOf } from './results'

const { signals } = vi.hoisted(() => ({ signals: vi.fn() }))
vi.mock('../../api/client', () => ({ api: { signals }, ApiError: Error }))
beforeEach(() => { signals.mockReset() })

const signal = (id: string, name: string, unit = '', value_table: Record<string, string> | null = null, kind = 'numeric') => ({ id, name, unit, kind, formula: null, inputs: null, value_table }) as unknown as SignalInfo
const groups = [{ id: 'g', name: 'Engine', kind: 'decoded', source: 'CAN 1', sample_count: 10, state: 'READY', signals: [
  signal('a', 'Speed <b>', 'rpm'), signal('b', 'State', '', { 0: 'Off', 2: 'Running' }), signal('c', 'Pressure', 'bar'), signal('t', 'Text', '', null, 'text'),
] }] as unknown as Group[]
const step = (id: string, more: Partial<AnalysisStep> = {}): AnalysisStep => ({ id, action: 'statistics', title: 'Statistics', why: 'To see it', detail: 'EngineSpeed', state: 'done', text: '', signals: [], ranges: [], sources: [], recordings: [], ...more })
const search = step('E2', { title: 'Search events', detail: 'Speed < 5', signals: ['a', 'c'], ranges: [{ start_ns: 4e9, end_ns: 5e9 }, { start_ns: 60e9, end_ns: 60e9 }], search: { conditions: [{ signal: 'a', operator: '<', value: 5 }], match: 'all', least_ns: 0, total: 2 } })
const analysis: Analysis = {
  id: 'x', question: 'Why <b>slow</b>?', thread: 'x', begins: '', state: 'done', background: true, paused: false, by: 'Ann', mine: true, created_at: '2026-12-01T10:00:00Z', tags: ['ID.4', '<b>'], where: 'ESP*, <b>', outcome: 'open', case: null, cause: null, code: null, error: null, most_steps: 12, ruled_out: { 0: { by: 'Bob', note: 'The <i>pump</i> is new', at: '2026-12-02T10:00:00Z' } },
  steps: [step('E1', { text: '<script>alert(1)</script>\nR1 (9 s long): never true', recordings: [{ name: 'R1', id: 'm2', filename: 'b&b.blf' }, { name: 'R2', id: 'm3', filename: 'c.blf' }] }), search],
  result: {
    summary: 'It is "slow".', open: [], offers: [{ kind: 'events', title: 'Running slowly', conditions: [{ signal: 'b', operator: '=', value: 2 }], match: 'all', least_ns: 0 }],
    causes: [{ title: 'Fuel', why: '', likelihood: 'low', evidence: [] }, { title: 'Air leak', why: 'The speed drops.', likelihood: 'high', evidence: ['E1', 'E2'] }],
    advice: [{ kind: 'test', text: 'Measure the pressure', why: '', evidence: [] }, { kind: 'fix', text: 'Replace the hose', why: '', evidence: [] }],
  },
}
const about: About = { id: 'm1', filename: 'a<i>.blf', format: 'blf', start_time_ns: null, duration_ns: 100e9 }
const data = (id: string, values: (number | null)[], more: Partial<SeriesData> = {}): SeriesData => ({ id, status: 'ready', kind: 'numeric', discrete: false, value_table: null, t_ns: values.map((_, i) => 3e9 + i * 1e9), values, index: [], samples: values.length, reduced: false, first_ns: 3e9, last_ns: null, ...more })

it('makes a page in which no text is code', () => {
  const page = reportPage(analysis, about, groups)
  expect(page).not.toMatch(/<script|<b>slow|<i>pump|a<i>/)
  for (const text of ['&lt;script&gt;', 'a&lt;i&gt;.blf', 'R1 b&amp;b.blf (9 s long)', '<li>R2: c.blf</li>', 'href="#E1" title="This recording · Statistics"', 'This recording contains no evidence for it.', 'Search events: State = Running', '<dd>100.0 s</dd>', 'ID.4, &lt;b&gt;', 'ESP*, &lt;b&gt;', 'Ruled out by Bob: The &lt;i&gt;pump&lt;/i&gt; is new']) expect(page).toContain(text)
  expect(page.indexOf('Replace the hose')).toBeLessThan(page.indexOf('Further tests'))
  for (const text of ['Open points', '<h2>Curves', 'Open the recording', 'Measured']) expect(page).not.toContain(text)
  expect(page).not.toContain('Assumptions')
  expect(reportPage({ ...analysis, result: { ...analysis.result!, assumed: ['It is the <first> stop'] } }, about, groups)).toMatch(/Assumptions.*\s*.*It is the &lt;first&gt; stop/)
  expect(reportPage({ ...analysis, where: '' }, about, groups)).not.toContain('Look only in')
  expect(reportPage({ ...analysis, result: null }, about, groups)).toContain('Steps of the assistant')
  expect(reportName('drive.1.blf', 'Why does it  stall? Ü!')).toBe('drive.1_why_does_it_stall_ü.html')
  expect(reportName('drive.blf', '???')).toBe('drive_report.html')
})

it('says first what people have found out, and puts the real cause on top', () => {
  const page = (x: Partial<Analysis>) => reportPage({ ...analysis, ...x }, about, groups)
  expect(page({})).toContain('Not confirmed</span> The actual cause has not been')
  expect(page({}).indexOf('<h3>Air leak')).toBeLessThan(page({}).indexOf('<h3>Fuel')) // which is ruled out
  const found = page({ outcome: 'confirmed', cause: 0, case: { id: 'k', title: 'Old <hose>' } })
  expect(found).toContain('Confirmed</span> The cause was: Fuel. See the case “Old &lt;hose&gt;” in the knowledge.')
  expect(found.indexOf('<h3>Fuel')).toBeLessThan(found.indexOf('<h3>Air leak'))
  expect(found).not.toContain('Ruled out by Bob') // a case counts more than what was said before
  expect(page({ outcome: 'confirmed' })).toContain('The actual cause differs from the causes below.')
  expect(page({ outcome: 'wrong' })).toContain('The causes below were reviewed and ruled out.')
  expect(page({ outcome: 'settled', result: { ...analysis.result!, causes: [] } })).not.toContain('No case needed')
})

it('looks like the answer in the tool', () => {
  const page = reportPage(analysis, about, groups)
  expect(page.match(/<i class="on">/g)).toHaveLength(3) // Likely. The other cause is ruled out.
  expect(page).toMatch(/likelihood high">.*Likely<\/span> <h3>Air leak<\/h3> <a class="chip from-recording" href="#E1"/)
  expect(page).toMatch(/likelihood no">.*Ruled out<\/span> <h3>Fuel/)
  expect(page).toContain('This recording <b>2</b>')
  expect(page).not.toContain('chip from-recording unused') // the cause relies on both steps
  expect(page).not.toMatch(/NaN|undefined/)
  const idle = reportPage({ ...analysis, result: { ...analysis.result!, causes: [] } }, about, groups)
  expect(idle).toContain('chip from-recording unused')
})

it('tells that the recording of an answer is gone', () => {
  const kept = { ...analysis, recording: about, start_ns: 1e9, end_ns: 2e9, signals: [], outdated: true, kept_at: '2026-12-05T10:00:00Z', again: null } as KeptAnalysis
  const page = reportPage(kept, about, groups)
  for (const text of ['so there are no curves', 'This answer was marked as outdated', '1.000 to 2.000 s']) expect(page).toContain(text)
})

it('draws what the AI wants to show, and the events that a cause relies on', () => {
  const one = plan(analysis, groups, 100e9)
  expect(one).toEqual([{ title: 'Speed < 5', step: 'E2', signals: ['a', 'c'], more: 0, view: { start: 3e9, end: 6e9 } }])
  const offers = (view: object, ids = ['c', 'a', 't', 'gone']) => plan({ ...analysis, result: { ...analysis.result!, offers: [{ kind: 'signals', title: 'Both', signals: ids, ...view }] } }, groups, 100e9)
  // The event is in this picture already, and only numbers can be drawn.
  expect(offers({ start_ns: 0, end_ns: 10e9 })).toEqual([{ title: 'Both', step: null, signals: ['c', 'a'], more: 0, view: { start: 0, end: 10e9 } }])
  expect(offers({})).toHaveLength(1)
  expect(offers({ start_ns: 20e9, end_ns: 30e9 })).toHaveLength(2)
  expect(offers({ start_ns: 0, end_ns: 10e9 }, ['c'])).toHaveLength(2)
  expect(offers({ start_ns: 99e9, end_ns: 99e9 })[0]!.view).toEqual({ start: 97e9, end: 100e9 })
  expect(offers({}, ['t'])).toEqual(one)
  expect(marksOf(one[0]!, { start: 3e9, end: 6e9 }, analysis.steps)).toEqual({ step: search, ranges: [{ start: 4e9, end: 5e9 }] })
})

it('draws curves with their events and numbers', () => {
  const [figure] = plan(analysis, groups, 100e9)
  const html = drawn(figure!, 0, [data('a', [10, 4, null, 8])], 100e9, analysis, groups)
  expect(html).toContain('Shaded: Speed &lt;b&gt; &lt; 5, 2 times in the recording (<a href="#E2">E2</a>)')
  expect(html).toContain('Without Pressure: no values at this time')
  expect(html).toContain('<td>4</td><td>10</td><td>rpm</td>')
  expect(html.match(/<rect x="\d/g)).toHaveLength(2) // one event, and the edge of the lane
  expect(html.match(/ d="(M[^"]*L[^"]*)"/)![1]!.match(/M/g)).toHaveLength(2) // the gap stays a gap
  expect(html).not.toMatch(/NaN|Infinity|<b>;/)
  const states = drawn({ ...figure!, step: null, signals: ['b'] }, 0, [data('b', [0, 2, 0], { discrete: true, value_table: { 0: 'Off', 2: 'Running' } })], 100e9, analysis, groups)
  expect(states).toContain('>Running</text>')
  expect(states).toContain('<td>Off</td><td>Running</td>')
  expect(drawn({ ...figure!, view: null }, 0, [data('a', [1])], null, analysis, groups)).not.toMatch(/NaN|Infinity/)
})

it('waits for signals that are read, and tells why there is no curve', async () => {
  vi.useFakeTimers()
  signals.mockResolvedValueOnce({ duration_ns: 100e9, signals: [{ id: 'a', status: 'pending' }] }).mockResolvedValue({ duration_ns: 100e9, signals: [data('a', [1, 2, 3]), data('c', [1, 1, 1])] })
  const wanted = curvesOf('m1', analysis, groups, 100e9)
  await vi.advanceTimersByTimeAsync(700)
  expect((await wanted)[0]).toContain('<svg')
  expect(signals).toHaveBeenCalledTimes(2)
  vi.useRealTimers()
  signals.mockRejectedValue(new Error('The server is <busy>'))
  const [figure] = await curvesOf('m1', analysis, groups, 100e9)
  expect(figure).toContain('The server is &lt;busy&gt;')
  expect(figure).not.toContain('<svg')
})

it('reads lists of signals as tables', () => {
  const text = 'Found 2:\nsignal|name|message|unit|comment|states|channel\nS1|Speed|Engine|rpm|||CAN 1\nS2|State|Engine\n\nMore below\na|b'
  expect(partsOf(text)).toEqual([
    { kind: 'text', text: 'Found 2:' },
    { kind: 'table', head: ['Short', 'Signal', 'Message', 'Unit', 'From'], rows: [['S1', 'Speed', 'Engine', 'rpm', 'CAN 1'], ['S2', 'State', 'Engine', '', '']] },
    { kind: 'text', text: 'More below\na|b' },
  ])
  expect(partsOf('signal|name|message')).toEqual([{ kind: 'text', text: 'signal|name|message' }])
})
