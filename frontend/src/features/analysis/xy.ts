import { create } from 'zustand'
import type { Group, SignalInfo } from '../../api/types'
import { signalsOf } from '../workspace/compare'

interface XyState { x: string | null; y: string | null; range: 'view' | 'probes'; timed: boolean /* the color says when */ }
const initial: XyState = { x: null, y: null, range: 'view', timed: false }

/** Kept while other panels are open. */
export const useXy = create<XyState>()(() => initial)
export const resetXy = () => useXy.setState(initial)

/** The chosen signals. Until the user chooses, the first two of the selection or of the graph. */
export function pairOf(chosen: Pick<XyState, 'x' | 'y'>, selected: string[], plotted: string[], groups: Group[]) {
  const byId = signalsOf(groups)
  const free = (selected.length > 1 ? selected : plotted).filter((id) => byId.has(id) && id !== chosen.x && id !== chosen.y)
  const take = (id: string | null): SignalInfo | null => (byId.get(id ?? '') ?? byId.get(free.shift() ?? ''))?.signal ?? null
  return { x: take(chosen.x), y: take(chosen.y) }
}

/** The limits of an axis with some space around the values. */
export function limits(values: number[]): [number, number] {
  let min = Infinity
  let max = -Infinity
  for (const v of values) { if (v < min) min = v; if (v > max) max = v }
  if (min > max) return [0, 1]
  const space = (max - min) * 0.04 || Math.abs(min) * 0.1 || 1
  return [min - space, max + space]
}

export interface Plot { left: number; top: number; width: number; height: number; x: [number, number]; y: [number, number] }
export const toX = (p: Plot, v: number) => p.left + ((v - p.x[0]) / (p.x[1] - p.x[0])) * p.width
export const toY = (p: Plot, v: number) => p.top + p.height - ((v - p.y[0]) / (p.y[1] - p.y[0])) * p.height

export const TIME_STEPS = 12
/** Which step of the colors a time has: 0 at the start of the range, and the last one at its end */
export const stepOf = (t: number, { start, end }: { start: number; end: number }) => (end > start ? Math.min(Math.max(Math.floor(((t - start) / (end - start)) * TIME_STEPS), 0), TIME_STEPS - 1) : 0)
/** From faint to strong. Between the color of the paper and that of the signal, and from there on to that of the text, so that it also works in the dark. */
export const colorAt = (step: number, paint: string, paper: string, ink: string) => {
  const at = step / (TIME_STEPS - 1)
  return at < 0.6 ? `color-mix(in srgb, ${paint} ${Math.round(35 + (at / 0.6) * 65)}%, ${paper})` : `color-mix(in srgb, ${paint} ${Math.round(100 - ((at - 0.6) / 0.4) * 65)}%, ${ink})`
}

/** The point closest to the pointer, if there is one nearby. */
export function closestPoint(data: { x: number[]; y: number[] }, plot: Plot, x: number, y: number, reach = 24): number | null {
  let best = reach ** 2
  let found: number | null = null
  for (let i = 0; i < data.x.length; i++) {
    const d = (toX(plot, data.x[i]!) - x) ** 2 + (toY(plot, data.y[i]!) - y) ** 2
    if (d < best) { best = d; found = i }
  }
  return found
}
