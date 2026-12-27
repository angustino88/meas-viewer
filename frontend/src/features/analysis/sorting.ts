import { useMemo, useState } from 'react'

type Order = { by: number; down: boolean } | null
export interface Sorting { by: Order; click: (column: number) => void; can: (column: number) => boolean }

/**
 * Rows in the order of a column, after a click on its header. `values` has one for each column that can be sorted.
 * Of numbers, the largest come first. The third click goes back to the usual order.
 * `keys`: what the columns are, if the user can hide some. A hidden column does not sort.
 */
export function useSorted<T>(rows: T[], values: (((row: T) => number | string | null) | null)[], keys?: string[]): { rows: T[]; sorting: Sorting } {
  const [chosen, setChosen] = useState<{ key: string | number; down: boolean } | null>(null)
  const at = chosen === null ? -1 : typeof chosen.key === 'number' ? chosen.key : keys!.indexOf(chosen.key)
  const by: Order = chosen && at >= 0 ? { by: at, down: chosen.down } : null
  const setBy = (order: Order) => setChosen(order && { key: keys?.[order.by] ?? order.by, down: order.down })
  const sorted = useMemo(() => (by ? sortBy(rows, values[by.by]!, by.down) : rows), [rows, by?.by, by?.down])
  const click = (column: number) => {
    const first = rows.some((r) => typeof values[column]!(r) === 'number')
    setBy(by?.by !== column ? { by: column, down: first } : by.down === first ? { by: column, down: !first } : null)
  }
  return { rows: sorted, sorting: { by, click, can: (column) => !!values[column] } }
}

/** Rows without a value are last, both ways. */
export function sortBy<T>(rows: T[], value: (row: T) => number | string | null, down: boolean): T[] {
  return rows.map((row) => ({ row, x: value(row) })).sort(({ x }, { x: y }) => {
    if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1
    const order = typeof x === 'string' ? x.localeCompare(String(y)) : x - Number(y)
    return down ? -order : order
  }).map(({ row }) => row)
}
