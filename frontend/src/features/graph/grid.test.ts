import { afterEach, beforeEach, expect, it, vi } from 'vitest'

vi.mock('../../api/client', () => ({ api: { settings: vi.fn().mockResolvedValue({ grid: { grid: 'dashes', last: 'dashes' } }), saveSetting: vi.fn().mockResolvedValue(undefined) } }))

let store: Map<string, string>
beforeEach(() => {
  store = new Map()
  vi.stubGlobal('localStorage', { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => store.set(k, v), removeItem: (k: string) => store.delete(k) })
  vi.resetModules()
})
afterEach(() => vi.unstubAllGlobals())
const load = () => import('./grid')

it('begins with lines, and keeps what was chosen', async () => {
  const one = await load()
  expect(one.useGrid.getState().grid).toBe('lines')
  one.setGrid('dots')
  vi.resetModules()
  expect((await load()).useGrid.getState().grid).toBe('dots')
})

it('hides the grid with a key, and brings back the same one', async () => {
  const { setGrid, toggleGrid, useGrid } = await load()
  setGrid('dots')
  toggleGrid()
  expect(useGrid.getState().grid).toBe('none')
  toggleGrid()
  expect(useGrid.getState().grid).toBe('dots')
})

it('does not trust what was saved', async () => {
  for (const [saved, grid] of [['{"grid":"none","last":"none"}', 'none'], ['{"grid":"stars"}', 'lines'], ['5', 'lines'], ['{', 'lines']] as const) {
    store.set('grid', saved)
    vi.resetModules()
    const { toggleGrid, useGrid } = await load()
    expect(useGrid.getState().grid).toBe(grid)
    if (grid === 'none') { toggleGrid(); expect(useGrid.getState().grid).toBe('lines') }
  }
})

it('takes over the grid that was chosen on another PC', async () => {
  const { useGrid } = await load()
  await (await import('../../shared/settings')).loadSettings('ann')
  expect(useGrid.getState().grid).toBe('dashes')
})

it('puts four columns of dots between two times with a label', async () => {
  const { dotTimes } = await load()
  const times = dotTimes({ start: 0.5e9, end: 10e9 }, 900) // a label for each second
  expect(times[0]).toBe(0.6e9)
  expect(times.at(-1)).toBe(10e9)
  expect(times).toHaveLength(48)
  expect(dotTimes({ start: 5, end: 5 }, 900)).toHaveLength(1)
})
