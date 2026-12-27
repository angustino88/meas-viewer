import { useMemo } from 'react'
import { type ChoosableColumn, type ColumnChoice, columnChoice } from '../../shared/columnChoice'
import type { Column } from './RowList'
import { type Sorting, useSorted } from './sorting'
import { type Resizing, useResized } from './widths'

/** `name` and `about` are for the menu, when the title and the hint are not enough there. */
export type TableColumn = Column & Partial<ChoosableColumn> & { hidden?: true /* until the user shows it */ }
/** A list whose columns the user can show, hide and drag. `name` is what the settings call it. */
export interface ListTable<K extends string> { name: string; columns: Record<K, TableColumn>; choice: ColumnChoice<K> }

export function listTable<K extends string>(name: string, columns: Record<K, TableColumn>): ListTable<K> {
  const choosable = (c: TableColumn): ChoosableColumn => ({ name: c.name ?? c.title.replace(/ \(.*\)$/, ''), about: c.about ?? c.hint, always: c.always, usual: c.hidden ? undefined : true })
  const all = Object.fromEntries(Object.entries<TableColumn>(columns).map(([key, c]) => [key, choosable(c)])) as Record<K, ChoosableColumn>
  return { name, columns, choice: columnChoice('table-columns', all, name) }
}

/** What to draw. `fit` has widths that depend on the rows, and `without` is a column that is empty now. */
export function useListTable<K extends string>({ name, columns: all, choice }: ListTable<K>, fit?: Partial<Record<K, string>>, without?: K): { keys: K[]; columns: Column[]; resizing: Resizing } {
  const shown = choice.use((s) => s.shown)
  const keys = useMemo(() => shown.filter((key) => key !== without), [shown, without])
  const usual = useMemo(() => keys.map((key): Column => ({ ...all[key], width: fit?.[key] ?? all[key].width })), [all, keys, fit])
  return { keys, ...useResized(name, keys, usual) }
}

/** The rows in the order of a column that is shown. A column without a value here does not sort. */
export function useSortedBy<K extends string, T>({ choice }: ListTable<K>, rows: T[], values: Partial<Record<K, (row: T) => number | string | null>>): { rows: T[]; sorting: Sorting } {
  const keys = choice.use((s) => s.shown)
  return useSorted(rows, keys.map((key) => values[key] ?? null), keys)
}
