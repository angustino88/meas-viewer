import { expect, test } from 'vitest'
import { type Attempt, whoOf } from './attempts'

const said = (of: Partial<Attempt>): Attempt => ({ id: 'a', result: 'worked', where: '', done: '', at: '2026-05-04T10:00:00Z', own: false, mine: false, earlier: false, hidden: false, ...of })

test('nobody reads which other team it was', () => {
  expect(whoOf(said({ mine: true, own: true }))).toBe('this workspace · 4 May 2026')
  expect(whoOf(said({ own: true }))).toBe('the team of this case · 4 May 2026')
  expect(whoOf(said({ earlier: true, hidden: true }))).toBe('another team · 4 May 2026 · about an earlier text · the details stay in that workspace')
})
