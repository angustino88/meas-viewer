import { create } from 'zustand'
import { onSetting, readSetting, saveSetting } from '../../shared/settings'
import type { Range } from '../workspace/store'
import { timeTicks } from './time'

/** The grid behind the curves. It is a matter of taste, so everyone has an own one for all recordings. */
export const GRIDS = { lines: 'Lines', dashes: 'Dashes', dots: 'Dots', none: 'No grid' }
export type Grid = keyof typeof GRIDS

const KEY = 'grid'
interface Saved { grid: Grid; last: Grid } // last: what the key G brings back
const isGrid = (v: unknown): v is Grid => typeof v === 'string' && Object.hasOwn(GRIDS, v)
function read(): Saved {
  const saved = readSetting(KEY) as Partial<Saved> | null
  const last = isGrid(saved?.last) && saved.last !== 'none' ? saved.last : 'lines'
  return { grid: isGrid(saved?.grid) ? saved.grid : last, last }
}
export const useGrid = create<Saved>()(read)
onSetting(KEY, () => useGrid.setState(read()))

export function setGrid(grid: Grid) {
  useGrid.setState((s) => ({ grid, last: grid === 'none' ? s.last : grid }))
  saveSetting(KEY, useGrid.getState())
}
export const toggleGrid = () => setGrid(useGrid.getState().grid === 'none' ? useGrid.getState().last : 'none')

/** Times of the columns of dots. They stand closer than the labels, so that the dots are as far apart in time as in height. */
export function dotTimes(view: Range, width: number): number[] {
  const { step } = timeTicks(view, width)
  const part = step / 5
  const first = Math.ceil(view.start / part)
  return Array.from({ length: Math.max(0, Math.floor(view.end / part) - first + 1) }, (_, i) => (first + i) * part)
}
