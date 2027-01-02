import { expect, it } from 'vitest'
import type { Analysis, RequirementCheck, StatusColumn } from '../../api/types'
import { reportPage } from './report'
import { allowed, inOrder, leftOut, requirementSays, statusProblem } from './requirements'

const check = (more: Partial<RequirementCheck> = {}): RequirementCheck => ({
  id: 'AEB-REQ-12', text: 'The brake light <b>shall</b> be on.', entry: 'e', title: 'Brake', part: 0, when: 'Brake == 1', must: 'Light == 1', state: 'not_met', why: '', signals: ['a', 'b'],
  delay_ns: 2e8, applied: 4, short: 0, total: 1, different_ns: 3e9, unknown_ns: 0, start_ns: 0, end_ns: 60e9, times: [{ start_ns: 5e9, end_ns: 8e9, values: [{ signal: 'b', name: 'Light', value: '0 (Off)' }] }], ...more,
})

it('says what a check means, and nothing more', () => {
  expect(requirementSays(check())).toBe('It was not met once, for 3.0 s in total.')
  expect(requirementSays(check({ different_ns: 9e7 }))).toBe('It was not met once, for 0.090 s in total.')
  expect(requirementSays(check({ total: 3, unknown_ns: 2e9 }))).toBe('It was not met 3 times, for 3.0 s in total. Unknown for 2.0 s, because required data was not recorded.')
  expect(requirementSays(check({ state: 'met', total: 0 }))).toBe('It applied 4 times, and was always met.')
  expect(requirementSays(check({ state: 'met', when: '' }))).toBe('It was always met in this recording.')
  expect(requirementSays(check({ state: 'untested' }))).toBe('The situation for it was never in this recording.')
  expect(requirementSays(check({ state: 'untested', short: 2 }))).toBe('The situation for it never lasted long enough in this recording.')
  expect([check(), check({ when: '' }), check({ when: '', delay_ns: 0 })].map(allowed)).toEqual([', after 0.20 s at the latest', ', or untrue for 0.20 s at most', ''])
  expect(requirementSays(check({ state: 'unknown', why: 'The light is not recorded.' }))).toBe('The light is not recorded.')
  expect(requirementSays(check({ state: 'unknown' }))).toBe('The recording does not have what decides.')
})

it('shows first what is not met', () => {
  const all = (['met', 'untested', 'not_met', 'unknown', 'met'] as const).map((state, i) => check({ state, id: `R${i}` }))
  expect(inOrder(all).map((x) => x.id)).toEqual(['R2', 'R3', 'R1', 'R0', 'R4'])
})

it('has the requirements in the report, in the answer and in the step', () => {
  const step = { id: 'E1', title: 'Check a requirement', why: '', detail: 'AEB-REQ-12', state: 'done', text: 'RAW', signals: [], ranges: [], search: null, sources: [], recordings: [], requirement: check() }
  const x = {
    id: 'x', question: 'Is it met?', by: 'Ann', created_at: '2026-12-01T10:00:00Z', tags: [], where: '', outcome: 'open', cause: null, ruled_out: {}, code: null, steps: [step],
    result: { summary: 'S', advice: [], offers: [], open: [], causes: [], requirements: [check()] },
  } as unknown as Analysis
  const page = reportPage(x, { id: 'm', filename: 'a.blf', format: 'blf', start_time_ns: null, duration_ns: 1e9 }, [])
  for (const text of ['<h2>Requirements</h2>', 'Not met', 'When: Brake == 1', 'Must be true: Light == 1', 'Light: 0 (Off)', '&lt;b&gt;shall']) expect(page).toContain(text)
  expect(page.split('AEB-REQ-12</b>')).toHaveLength(3)
  expect(page).not.toContain('RAW')
})

it('says when nobody knows what a status means', () => {
  const problem = (status: Partial<StatusColumn> | undefined, outdated = false) => statusProblem({ details: { status: status && { column: null, columns: ['Phase'], chosen: false, unknown: 0, ...status } }, outdated })
  expect(problem({ column: 'Phase', unknown: 1 })).toBe('The meaning of one value of “Phase” is not defined. The assistant treats these requirements as approved.')
  expect(problem({ column: 'Phase', unknown: 3 })).toContain('The meaning of 3 values of “Phase” is not defined.')
  expect(problem({ proposed: 'Phase' })).toContain('“Phase” may contain the status')
  for (const fine of [undefined, {}, { chosen: true }, { columns: [] }, { column: 'Phase' }]) expect(problem(fine)).toBeNull()
  expect(problem({ proposed: 'Phase' }, true)).toBeNull()
})

it('says what the assistant leaves out', () => {
  expect(leftOut({})).toBe('')
  expect(leftOut({ rejected: 1 })).toBe('1 is rejected: the assistant leaves it out, unless a question names the ID.')
  expect(leftOut({ rejected: 1200, drafts: 2 })).toBe('1,200 are rejected: the assistant leaves them out, unless a question names the ID. 2 are drafts: for the assistant, approved ones come first.')
})
