import { type ComponentProps, type MouseEvent, type ReactNode, useCallback, useState } from 'react'
import { ColumnsMenu, type MenuColumn } from '../trace/ColumnsMenu'
import type { ColumnChoice } from '../../shared/columnChoice'
import { type ListTable, useListTable } from './listTable'
import { RowList } from './RowList'
import { resetWidths } from './widths'

/** What has columns to choose: a list, or the trace. */
interface Choosable<K extends string> { name: string; choice: ColumnChoice<K> }

interface Props<K extends string> extends Omit<ComponentProps<typeof RowList>, 'columns' | 'cells' | 'wide' | 'resizing' | 'onHeadMenu'> {
  table: ListTable<K>
  cells: (row: number) => Record<K, ReactNode>
  fit?: Partial<Record<K, string>>
  without?: K
}

/** A long list. A right-click on its header chooses the columns, as the button "Columns" does. */
export function ChosenList<K extends string>({ table, cells, fit, without, ...rest }: Props<K>) {
  const { keys, columns, resizing } = useListTable(table, fit, without)
  const { menu, onHeadMenu } = useColumnsMenu(table)
  return (
    <>
      <RowList {...rest} columns={columns} wide resizing={resizing} onHeadMenu={onHeadMenu} cells={(i) => { const all = cells(i); return keys.map((key) => all[key]) }} />
      {menu}
    </>
  )
}

/** The menu of a table, for the header. */
export function useColumnsMenu<K extends string>(table: Choosable<K>) {
  const [at, setAt] = useState<{ x: number; y: number } | null>(null)
  const close = useCallback(() => setAt(null), [])
  const onHeadMenu = (e: MouseEvent) => { e.preventDefault(); setAt({ x: e.clientX, y: e.clientY }) }
  return { menu: at && <TableMenu key={`${at.x}/${at.y}`} of={table} at={at} onClose={close} />, onHeadMenu }
}

function TableMenu<K extends string>({ of: { name, choice: { columns, usual, use, set } }, at, onClose }: { of: Choosable<K>; at: { x: number; y: number }; onClose: () => void }) {
  const shown = use((s) => s.shown)
  const all = (Object.keys(columns) as K[]).map((key): MenuColumn => ({ key, ...columns[key], shown: shown.includes(key) }))
  return (
    <ColumnsMenu columns={all} at={at} onClose={onClose} onUsual={() => { set(usual); resetWidths(name) }}
      onToggle={(key) => set(shown.includes(key as K) ? shown.filter((k) => k !== key) : [...shown, key as K])} />
  )
}

/** Above every table, at the right end. */
export const ColumnsButton = <K extends string>({ of }: { of: Choosable<K> }) => <MenuButton menu={(at, close) => <TableMenu of={of} at={at} onClose={close} />} />

export function MenuButton({ menu }: { menu: (at: { x: number; y: number }, close: () => void) => ReactNode }) {
  const [at, setAt] = useState<{ x: number; y: number } | null>(null)
  const close = useCallback(() => setAt(null), [])
  return (
    <>
      <button type="button" title="Show or hide columns. A right-click on the header does the same" aria-haspopup="menu"
        onClick={(e) => { const box = e.currentTarget.getBoundingClientRect(); setAt({ x: box.left, y: box.bottom + 2 }) }}>Columns</button>
      {at && menu(at, close)}
    </>
  )
}
