import type uPlot from 'uplot'
import { useWorkspace, yKey } from '../workspace/store'

/** Signals with the same unit share a Y axis. States always get their own. */
export function scaleKey(s: { id: string; unit: string; discrete: boolean; value_table: unknown }): string {
  return s.value_table || (s.discrete && !s.unit) ? `state:${s.id}` : `unit:${s.unit}`
}

/** Automatic range, unless the user has scaled this axis by hand. */
export function rangeFor(paneId: string, key: string): uPlot.Range.Function {
  return (_u, min, max) => {
    const chosen = useWorkspace.getState().yRanges[yKey(paneId, key)]
    if (chosen) return chosen
    if (min == null || max == null) return [0, 1]
    if (key.startsWith('state:')) return [min - 0.4, max + 0.4]
    if (min === max) return [min - 1, max + 1]
    const space = (max - min) * 0.08
    return [min - space, max + space]
  }
}

export function compact(v: number): string {
  const abs = Math.abs(v)
  if (abs >= 1e6 || (abs > 0 && abs < 1e-3)) return v.toExponential(1)
  return String(Number(v.toPrecision(6)))
}
