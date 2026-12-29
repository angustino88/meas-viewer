import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { asks, enough } from './asking'

beforeEach(() => {
  const kept = new Map<string, string>()
  vi.stubGlobal('localStorage', { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, x: string) => kept.set(k, x) })
  vi.useFakeTimers({ now: Date.parse('2026-12-01T08:00:00Z') })
})
afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers() })

it('leaves people alone for some hours after an answer', () => {
  expect(asks()).toBe(true)
  enough()
  expect(asks()).toBe(false)
  vi.advanceTimersByTime(11 * 3_600_000)
  expect(asks()).toBe(false)
  vi.advanceTimersByTime(2 * 3_600_000)
  expect(asks()).toBe(true)
})

it('asks without a storage too', () => {
  vi.stubGlobal('localStorage', { getItem: () => { throw new Error('denied') }, setItem: () => { throw new Error('denied') } })
  enough()
  expect(asks()).toBe(true)
})
