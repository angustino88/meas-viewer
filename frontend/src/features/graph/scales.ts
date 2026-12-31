import type uPlot from 'uplot'
import { type Range, useWorkspace, yKey } from '../workspace/store'
import { type Series, span } from './curve'

/** Signals with the same unit share a Y axis. States and stacked signals get their own. */
export function scaleKey(s: { id: string; unit: string; discrete: boolean; value_table: unknown }, bands: string[] = []): string {
  if (bands.includes(s.id)) return `band:${s.id}`
  return s.value_table || (s.discrete && !s.unit) ? `state:${s.id}` : `unit:${s.unit}`
}

/**
 * Smallest and largest value in the view. A slow signal can have no sample inside it, but
 * its line still crosses the view, so the sample on each side counts as well.
 */
export function extremes(series: Series, view: Range): number[] {
  const [from, to] = span(series, view)
  let min = Infinity
  let max = -Infinity
  for (let i = from; i <= to; i++) {
    const v = series.values[i]
    if (v == null) continue
    if (v < min) min = v
    if (v > max) max = v
  }
  return min === Infinity ? [] : [min, max]
}

/** What every Y axis shows right now, so that keys can move and scale it. */
export const currentY = new Map<string, [number, number]>()

/** Automatic range, unless the user has scaled this axis by hand. */
export function rangeFor(paneId: string, key: string, series: () => Series[], place = { index: 0, count: 1, state: key.startsWith('state:') }): uPlot.Range.Function {
  return () => {
    const range = decide()
    currentY.set(yKey(paneId, key), range)
    return range
  }

  function decide(): [number, number] {
    const chosen = useWorkspace.getState().yRanges[yKey(paneId, key)]
    if (chosen) return chosen
    const view = useWorkspace.getState().view
    const ends = view ? series().flatMap((s) => extremes(s, view)) : []
    if (!ends.length) return [0, 1]
    const min = Math.min(...ends)
    const max = Math.max(...ends)
    const space = place.state ? 0.4 : min === max ? 1 : (max - min) * 0.08
    const height = max - min + 2 * space
    // A stacked signal fills only its part of the lane, so its axis reaches far beyond it.
    return [min - space - (place.count - 1 - place.index) * height, max + space + place.index * height]
  }
}

export function compact(v: number): string {
  const abs = Math.abs(v)
  if (abs >= 1e6 || (abs > 0 && abs < 1e-3)) return v.toExponential(1)
  return String(Number(v.toPrecision(6)))
}

export const MOST_AXES = 4

/** The Y axes to show. With many units, the axis of the selected signal is always one of them. */
export function shownAxes(keys: string[], active: string | undefined): string[] {
  if (keys.length <= MOST_AXES) return keys
  const first = keys.slice(0, MOST_AXES)
  return !active || first.includes(active) || !keys.includes(active) ? first : [...first.slice(0, -1), active]
}

/** Round values between two limits, at least `space` pixels apart on `height` pixels. `steps`: only these, instead of round decimal ones. */
export function ticksBetween(min: number, max: number, height: number, space: number, whole = false, steps?: number[]): number[] {
  const least = Math.max(((max - min) / height) * space, whole ? 1 : 0)
  if (!(least > 0) || !Number.isFinite(least)) return []
  const power = 10 ** Math.floor(Math.log10(least))
  const step = (steps ?? [1, 2, 5, 10].map((m) => m * power)).find((x) => x >= least * 0.9999)
  if (!step) return []
  const ticks = []
  for (let i = Math.ceil(min / step); i * step <= max; i++) ticks.push(i * step)
  return ticks
}
