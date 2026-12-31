import { expect, test } from 'vitest'
import { about, type Finding, partOf, stateOf, trustOf } from './sharing'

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
})

test('what is published needs no word', () => {
  expect(['published', 'review', 'local', 'rejected'].map(stateOf)).toEqual(['', 'awaiting review', 'workspace only', 'rejected'])
})
