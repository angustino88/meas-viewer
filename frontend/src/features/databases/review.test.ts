import { describe, expect, it } from 'vitest'
import type { DatabaseMessageHead, MessageDifference } from '../../api/types'
import { differencesTable, type ListRow, type Repeated } from './compare'
import { messageKey, nodeKey, perPerson, reviewKey, shortKey } from './review'

const head = (number: number): DatabaseMessageHead => ({ name: 'M', number, id: number, extended: false, containers: [] })
const group: Repeated = { key: '["GPS","GNSS"]', what: 'receivers', ofSignals: true, before: 'GPS', after: 'GNSS', level: 'harmless', note: null, members: [], messages: 10 }

describe('the key of a review', () => {
  it('means exactly the two messages that are compared', () => {
    const keys = [[head(3), head(5)], [head(3), null], [null, head(3)], [head(3), head(6)]].map(([before, after]) => messageKey({ before: before!, after: after! }))
    expect(keys).toEqual(['3-5', '3-', '-3', '3-6'])
    expect(reviewKey({ key: 'x', level: 'check', d: { before: head(3), after: head(5) } as MessageDifference })).toBe('3-5')
  })

  it('is never too long for the server, and still another one for each text', () => {
    const long = 'x'.repeat(5000)
    const keys = [`${long}a`, `${long}b`].map((key) => reviewKey({ key, level: 'check', group: { ...group, key } }))
    expect(new Set(keys).size).toBe(2)
    for (const key of keys) expect(key.length).toBeLessThanOrEqual(200)
    expect(shortKey('short')).toBe('short')
    expect(nodeKey({ name: 'ESP', role: 'sends' })).toBe('sends ESP')
    expect(nodeKey(null)).toBe('')
  })
})

it('says how much each person has done', () => {
  const by = (name: string) => ({ key: '', by: name, at: '' })
  expect(perPerson([by('Ann'), by('Bob'), by('Bob')])).toBe('Bob: 2, Ann: 1')
})

it('has the comments on repeated changes in the table', () => {
  const said = (r: ListRow) => ({ by: null, comments: r.group ? 'Bob: Fine' : null })
  const [, row, ...more] = differencesTable([], 0, [group], said)
  expect(more).toEqual([])
  expect(row).toEqual([null, '10 messages', 'Changed', 'Harmless', null, 'Receiver', 'GPS', 'GNSS', null, null, null, 'Bob: Fine'])
  expect(differencesTable([], 0, [group], () => ({ by: null, comments: null }))).toHaveLength(1)
})
