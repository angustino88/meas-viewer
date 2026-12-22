import { beforeEach, expect, it } from 'vitest'
import type { Group, SignalInfo } from '../../api/types'
import { commandFor, run, SHORTCUTS, useLayout } from './shortcuts'
import { useWorkspace } from './store'

const signals = Array.from({ length: 100 }, (_, i) => ({ id: `s${i}`, name: `S${i}`, unit: '', discrete: false, value_table: null }) as unknown as SignalInfo)
const group = { id: 'g', name: 'G', signals } as unknown as Group
const state = () => useWorkspace.getState()
const press = (key: string, shift = false) => commandFor(key, shift)!.run(state())

beforeEach(() => {
  state().reset()
  state().setDuration(1_000_000)
  state().addMany(signals.map((signal) => ({ signal, group })))
})

it('uses every key only once', () => {
  const keys = Object.values(SHORTCUTS).flatMap((g) => Object.values(g).flatMap((c) => [...c.keys]))
  expect(new Set(keys).size).toBe(keys.length)
})

it('needs Shift only where a command asks for it', () => {
  expect(commandFor('?', true)?.label).toBe('Show the keyboard shortcuts')
  expect(commandFor('F', true)).toBe(commandFor('f', false))
  expect(commandFor('Delete', true)?.label).toBe('Remove all signals')
  expect(commandFor('Delete', false)?.label).toBe('Remove the selected signal')
  expect(commandFor('q', false)).toBeUndefined()
})

it('selects, isolates and removes signals', () => {
  press('ArrowDown'); press('ArrowDown')
  expect(state().active).toBe('s1')
  press('ArrowUp'); press('ArrowUp')
  expect(state().active).toBe('s0')
  press('o')
  expect(Object.values(state().signals).filter((s) => s.visible).map((s) => s.id)).toEqual(['s0'])
  press('o')
  expect(Object.values(state().signals).every((s) => s.visible)).toBe(true)
  press('Delete')
  expect(Object.keys(state().signals)).toHaveLength(99)
  press('Delete', true)
  expect(state().panes).toEqual([])
})

it('moves in time and stops at the ends of the recording', () => {
  press('+')
  expect(state().view).toEqual({ start: 250_000, end: 750_000 })
  press('PageDown')
  expect(state().view).toEqual({ start: 500_000, end: 1_000_000 })
  press('PageDown')
  expect(state().view).toEqual({ start: 500_000, end: 1_000_000 })
  press('Home')
  expect(state().view).toEqual({ start: 0, end: 500_000 })
  press('b')
  expect(state().probes).toEqual({ p1: 125_000, p2: 375_000 })
  run('between')
  expect(state().view).toEqual({ start: 112_500, end: 387_500 })
})

it('opens the help before the length of the recording is known', () => {
  state().reset()
  run('zoomIn') // nothing to zoom yet
  run('help')
  expect(useLayout.getState().help).toBe(true)
  run('help')
  expect(useLayout.getState().help).toBe(false)
})
