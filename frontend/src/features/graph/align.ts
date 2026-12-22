import uPlot from 'uplot'
import type { SeriesData } from '../../api/types'

type Series = Pick<SeriesData, 't_ns' | 'values'>

/**
 * Puts several signals on one time axis for uPlot.
 *
 * Downsampling picks other times for every signal, so they are joined here, where the
 * point count is bounded. In the result `null` is a gap, and `undefined` only means that
 * this signal has no point at that time.
 */
export function align(data: Series[]): uPlot.AlignedData {
  const tables = data.map((d) => [d.t_ns.map((t) => t / 1e9), d.values] as uPlot.AlignedData)
  if (tables.length === 1) return tables[0]!
  const joined = uPlot.join(tables) as [number[], ...(number | null | undefined)[][]]
  for (const values of joined.slice(1)) widenGaps(values)
  return joined as uPlot.AlignedData
}

/** A gap reaches from the last valid point to the next one, also across other signals' times. */
function widenGaps(values: (number | null | undefined)[]) {
  for (const step of [1, -1]) {
    let inGap = false
    for (let i = step === 1 ? 0 : values.length - 1; i >= 0 && i < values.length; i += step) {
      if (values[i] === null) inGap = true
      else if (values[i] !== undefined) inGap = false
      else if (inGap) values[i] = null
    }
  }
}
