import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { areHidden, hideNotes } from './notes'

let store: Map<string, string>
beforeEach(() => {
  store = new Map()
  vi.stubGlobal('localStorage', { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => store.set(k, v) })
})
afterEach(() => { vi.unstubAllGlobals() })

it('hides the notes of one recording until they are shown again', () => {
  expect(areHidden('a', ['cut off'])).toBe(false)
  hideNotes('a', ['cut off'], true)
  expect([areHidden('a', ['cut off']), areHidden('b', ['cut off'])]).toEqual([true, false])
  hideNotes('a', ['cut off'], false)
  expect(areHidden('a', ['cut off'])).toBe(false)
})

it('shows other notes, after the recording was processed again', () => {
  hideNotes('a', ['cut off'], true)
  expect(areHidden('a', ['cut off', 'something new'])).toBe(false)
})

it('forgets the oldest ones, and survives damaged storage', () => {
  for (let i = 0; i <= 100; i++) hideNotes(`r${i}`, ['x'], true)
  expect([areHidden('r0', ['x']), areHidden('r1', ['x']), areHidden('r100', ['x'])]).toEqual([false, true, true])
  store.set('hidden-notes', '{"damaged')
  expect(areHidden('r1', ['x'])).toBe(false)
  hideNotes('a', ['x'], true)
  expect(areHidden('a', ['x'])).toBe(true)
})
