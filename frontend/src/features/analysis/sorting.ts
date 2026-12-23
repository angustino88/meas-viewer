import { useMemo, useState } from 'react'

type Order = { by: number; down: boolean } | null
export interface Sorting { by: Order; click: (column: number) => void; can: (column: number) => boolean }

/**
 * Rows in the order of a column, after a click on its header. `values` has one for each column that can be sorted.
 * Of numbers, the largest come first. The third click goes back to the usual order.
 */
export function useSorted<T>(rows: T[], values: (((row: T) => number | string | null) | null)[]): { rows: T[]; sorting: Sorting } {
  const [by, setBy] = useState<Order>(null)
  const sorted = useMemo(() => (by ? sortBy(rows, values[by.by]!, by.down) : rows), [rows, by])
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
