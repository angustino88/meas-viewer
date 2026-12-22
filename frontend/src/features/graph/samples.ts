import type { SeriesData } from '../../api/types'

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

/** Sample points are only honest when every sample is there, and only useful with room. */
export const showsSamples = (data: Pick<SeriesData, 'reduced' | 'samples'>, width: number) =>
  !data.reduced && data.samples > 0 && width / data.samples >= 5
