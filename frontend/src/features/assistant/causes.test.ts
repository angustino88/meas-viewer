import { expect, it } from 'vitest'
import type { Analysis } from '../../api/types'
import { unprovedText, verdict } from './causes'
import { reportPage } from './report'
import { sourceOf } from './sources'

it('says which numbers nobody can find', () => {
  expect([{}, { unproved: [] }].map(unprovedText)).toEqual(['', ''])
  expect(unprovedText({ unproved: ['1.7 bar'] })).toBe('No step of the assistant has “1.7 bar”. Please check it yourself.')
  expect(unprovedText({ unproved: ['1.7 bar', 'ESP_Status'] })).toBe('No step of the assistant has “1.7 bar”, “ESP_Status”. Please check them yourself.')
})

it('only calls a cause good that also begins first', () => {
  const said = (['before', 'together', 'after', 'mixed', undefined] as const).map((order) => { const { label, tone } = verdict('fits', order); return `${label}: ${tone}` })
  expect(said).toEqual(['Fits, begins first: good', 'Fits, same time: some', 'Begins later: some', 'Fits: good', 'Fits: good'])
  expect(verdict('starts', 'before').label).toBe('Can have started it, begins first')
  expect(verdict('no', 'before').label).toBe('Does not fit')
})

it('has the test of a cause in the report, and the steps that nobody has asked for', () => {
  const step = { why: 'RAW', detail: '', state: 'done', text: 'T', signals: [], ranges: [], sources: [], recordings: [] }
  const tested = { state: 'no', cause: 'Door == 1', effect: 'Lamp = On', effects: 3, met: 1, causes: 1, alone: 0, during: 0.3, share: 0.1, begins_ns: null, missed: [] }
  const x = {
    id: 'x', question: 'Why?', by: 'Ann', created_at: '2026-12-01T10:00:00Z', tags: [], where: '', outcome: 'open', cause: null, ruled_out: {}, code: null,
    steps: [{ ...step, id: 'E1', title: 'What changed', given: true }, { ...step, id: 'E2', action: 'test_cause', title: 'Test a cause', why: 'Is it <the door>?', cause: tested }],
    result: { summary: 'S', advice: [], offers: [], open: [], unproved: ['1.7 bar'], causes: [{ title: 'Pump', why: '', likelihood: 'high', evidence: ['E2'], test: 'E2', tested: 'fits', order: 'together' }, { title: 'Door', why: '', likelihood: 'low', evidence: [], tested: '' }] },
  } as unknown as Analysis
  const page = reportPage(x, { id: 'm', filename: 'a.blf', format: 'blf', start_time_ns: null, duration_ns: 1e9 }, [])
  for (const text of ['Tested: Fits, same time', 'Tested: Does not fit', 'No step of the assistant has “1.7 bar”', 'Meadas always looks here first', '&lt;the door&gt;']) expect(page).toContain(text)
  expect(page).not.toContain('RAW')
  expect(page.split('Tested: ')).toHaveLength(3)
  expect(sourceOf(x.steps[1]!)).toBe('recording')
})
