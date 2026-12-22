import type { SeriesData } from '../../api/types'
import type { SignalStyle } from '../workspace/style'

type Series = Pick<SeriesData, 't_ns' | 'values' | 'index' | 'reduced'>

export interface Sample {
  t: number
  value: number | null // null: recorded, but invalid
  index: number // position in the recording, from 0
  gap: number | null // time since the previous sample, when that one is known
}

/** The recorded sample closest in time. With equal distance, the earlier one. */
export function nearestSample(data: Series, t: number): Sample | null {
  const { t_ns } = data
  if (!t_ns.length) return null
  let low = 0
  let high = t_ns.length - 1
  while (low < high) {
    const middle = (low + high) >> 1
    if (t_ns[middle]! < t) low = middle + 1
    else high = middle
  }
  const k = low > 0 && t - t_ns[low - 1]! <= t_ns[low]! - t ? low - 1 : low
  // Between two reduced points there are samples that were not sent.
  const direct = k > 0 && data.index[k]! - data.index[k - 1]! === 1
  return { t: t_ns[k]!, value: data.values[k]!, index: data.index[k]!, gap: direct ? t_ns[k]! - t_ns[k - 1]! : null }
}

/**
 * Size of the sample points, or 0 for none. They are only honest when every sample is
 * there, and only useful when they do not melt into a thick line.
 */
export function pointRadius(data: Pick<SeriesData, 'reduced' | 'samples'>, width: number): number {
  if (data.reduced || !data.samples) return 0
  const space = width / data.samples
  return space >= 6 ? 3.5 : space >= 3 ? 2 : 0
}

/** By default, sample points belong to the selected signals. Without a selection, to all. */
export function hasPoints(s: { id: string; style: Pick<SignalStyle, 'marks'> }, selected: string[]): boolean {
  if (s.style.marks !== 'selected') return s.style.marks === 'always'
  return !selected.length || selected.includes(s.id)
}
