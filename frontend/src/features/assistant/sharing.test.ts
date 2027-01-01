import { expect, test } from 'vitest'
import { about, type Finding, levelOf, partOf, shareOf, stateOf, tookOf, triedOf, trustOf } from './sharing'

const found = (kind: string, part: number | null = null): Finding => ({ kind, mode: 'review', text: 'x', part })

test('a list says each kind once', () => {
  expect(about([found('Password'), found('E-mail address'), found('Password')])).toBe('Password, E-mail address')
})

test('only a passage further down needs a link', () => {
  expect([null, 0, 7].map((x) => partOf(found('Password', x)))).toEqual([null, null, 7])
})

test('the evidence of a case, in few words', () => {
  expect(trustOf('Confirmed in 3 recordings · Reported case')).toBe('Confirmed in 3 recordings')
  expect(trustOf('Confirmed cause · Reported case')).toBe('Confirmed cause')
  expect(trustOf('Confirmed cause · Unchecked AI text')).toBe('Confirmed cause · Unchecked AI text')
  expect(trustOf('Reported case')).toBe('Reported case')
  expect(trustOf('Checked by an expert · Confirmed cause · Shown by signals')).toBe('Checked by an expert · Confirmed cause')
})

test('how well a case is proved', () => {
  expect([levelOf(0, 0), levelOf(2, 0), levelOf(3, 1), levelOf(4, 3), levelOf(5, 3)]).toEqual(['Unchecked AI text', 'Shown by signals', 'Confirmed cause', 'Confirmed in 3 recordings', 'Checked by an expert'])
  expect([levelOf(null, 0), levelOf(null, 1), levelOf(null, 2)]).toEqual(['', 'Confirmed cause', 'Confirmed in 2 recordings'])
})

test('what other teams say about a fix', () => {
  expect([[0, 0], [1, 0], [2, 1], [0, 2]].map(([solved, unsolved]) => triedOf({ solved: solved!, unsolved: unsolved! })))
    .toEqual(['', 'the fix helped 1 other team', 'the fix helped 2 other teams, and not 1', 'the fix did not help 2 other teams'])
  expect(triedOf({ solved: 1, unsolved: 0, own: 'worked' })).toBe('the fix worked for its team, the fix helped 1 other team')
  expect(triedOf({ solved: 3, unsolved: 0, own: 'worked', back: true })).toBe('the problem came back')
})

test('a few cases have no percentage', () => {
  expect([shareOf(0, 0), shareOf(2, 4), shareOf(2, 5), shareOf(1, 3)]).toEqual(['–', '2 of 4', '40 % (2 of 5)', '1 of 3'])
  expect([tookOf(null, 0), tookOf(3, 4), tookOf(0.25, 5), tookOf(6.4, 5), tookOf(72, 9)]).toEqual(['–', 'Too few (4)', '15 min (half of 5)', '6 h (half of 5)', '3 days (half of 9)'])
})

test('what is published needs no word', () => {
  expect(['published', 'review', 'local', 'rejected'].map(stateOf)).toEqual(['', 'awaiting review', 'workspace only', 'rejected'])
})
