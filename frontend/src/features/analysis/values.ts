import { create } from 'zustand'
import type { Group, HistogramBar, SignalInfo } from '../../api/types'
import { formatValue } from '../../shared/format'
import { signalsOf } from '../workspace/compare'

/** What was chosen by hand. It counts until another signal is selected in the graph. */
interface Picked { signal: string | null; during: string | null } // the signal that was selected then
export type RangeKind = 'view' | 'probes'

interface HistogramState extends Picked { range: RangeKind; measure: 'time' | 'samples' }
interface SpectrumState extends Picked { range: RangeKind; smooth: boolean; log: boolean }
interface TableState { rowsOf: string | null; changes: boolean; follow: boolean }

const histogram: HistogramState = { signal: null, during: null, range: 'view', measure: 'time' }
const spectrum: SpectrumState = { signal: null, during: null, range: 'view', smooth: false, log: false }
const table: TableState = { rowsOf: null, changes: false, follow: true }

/** Kept while other panels are open. */
export const useHistogram = create<HistogramState>()(() => histogram)
export const useSpectrum = create<SpectrumState>()(() => spectrum)
export const useTable = create<TableState>()(() => table)
/** Columns of the samples that are hidden. Another recording has other signals, so it begins with all of them. */
export const useHiddenSamples = create<{ hidden: string[] }>()(() => ({ hidden: [] }))
export function resetValues() {
  useHiddenSamples.setState({ hidden: [] })
  useHistogram.setState(histogram)
  useSpectrum.setState(spectrum)
  useTable.setState(table)
}

/** The signal that a panel shows: chosen in it, or else the one that is selected in the graph, or its first one. */
export function shownSignal({ signal, during }: Picked, active: string | null, plotted: string[], groups: Group[]): SignalInfo | null {
  const known = signalsOf(groups) // without those of compared recordings
  const chosen = signal && during === active ? signal : null
  const id = [chosen, active, signal, ...plotted].find((x) => x && known.has(x))
  return id ? known.get(id)!.signal : null
}

/** "12.3%", and never 0 for something that is there. */
export function formatShare(part: number, whole: number): string {
  if (!(whole > 0) || !part) return '0%'
  const percent = (part / whole) * 100
  return percent < 0.01 ? '< 0.01%' : `${Number(percent.toFixed(percent < 1 ? 2 : 1))}%`
}

export const shareOf = (bar: HistogramBar, measure: HistogramState['measure']) => (measure === 'time' ? bar.time_ns : bar.samples)

/** "Off", or "20 to 25" for a bar with a width. */
export const barName = ({ low, high }: Pick<HistogramBar, 'low' | 'high'>, table: Record<string, string> | null) =>
  (low === high ? table?.[low] ?? formatValue(low) : `${formatValue(low)} to ${formatValue(high)}`)

/** Frequencies with a unit that suits them. */
export function formatHz(hz: number): string {
  const [size, unit] = hz >= 1e6 ? [1e6, 'MHz'] : hz >= 1e3 ? [1e3, 'kHz'] : [1, 'Hz']
  return `${Number((hz / size).toPrecision(5))} ${unit}`
}

/** The place in a sorted list that is closest to a value. */
export function closest(sorted: number[], value: number): number {
  let low = 0
  let high = sorted.length - 1
  while (low < high) {
    const middle = (low + high) >> 1
    if (sorted[middle]! < value) low = middle + 1
    else high = middle
  }
  return low > 0 && value - sorted[low - 1]! < sorted[low]! - value ? low - 1 : low
}
