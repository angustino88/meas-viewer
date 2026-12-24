import type { StatisticsResult } from '../../api/types'
import type { PlottedSignal } from '../workspace/store'

type Ready = Extract<StatisticsResult, { status: 'ready' }>
export interface Row { signal: PlottedSignal; result: Ready | null; states: Record<string, string> | null }
export const NUMBERS = ['min', 'max', 'mean', 'rms', 'deviation'] as const
export const TITLES = ['Signal', 'Unit', 'Min', 'Max', 'Mean', 'RMS', 'Std dev', 'Samples', 'Invalid']

/** The numbers of a row. A mean of states says nothing, so they have none. */
export const numbersOf = ({ result, states }: Pick<Row, 'result' | 'states'>) =>
  NUMBERS.map((k) => (!result || (states && k !== 'min' && k !== 'max') ? null : result[k]))

/** For other programs: numbers in full, and states with their names. */
export const statisticsTable = (rows: Row[]): (string | number | null)[][] => [TITLES, ...rows.map((r) => [
  r.signal.name, r.signal.unit, ...numbersOf(r).map((v) => (v !== null && r.states?.[v]) || v), r.result?.count ?? null, r.result?.invalid ?? null,
])]
