import { expect, it } from 'vitest'
import { ago, initials } from './notifications'

it('makes initials of names', () => {
  expect(initials('Ann Example')).toBe('AE')
  expect(initials('Example, Ann Maria (XY/ABC1)')).toBe('AE')
  expect(initials('Ann')).toBe('A')
  expect(initials('jean-luc von der Beispiel')).toBe('JB')
  expect(initials('Đặng Hữu Ánh')).toBe('ĐÁ')
  expect(initials('')).toBe('?')
})

it('says how long ago something was', () => {
  const now = Date.parse('2026-12-20T12:00:00Z')
  const at = (text: string) => ago(text, now)
  expect(at('2026-12-20T12:00:30Z')).toBe('Now') // the clock of the server can be ahead
  expect(at('2026-12-20T11:59:30Z')).toBe('Now')
  expect(at('2026-12-20T11:01:00Z')).toBe('59 min ago')
  expect(at('2026-12-20T09:59:00Z')).toBe('2 h ago')
  expect(at('2026-12-19T11:00:00Z')).toBe('Yesterday')
  expect(at('2026-12-14T11:00:00Z')).toBe('6 days ago')
  expect(at('2026-12-01T11:00:00Z')).toBe('1 Dec 2026')
})
