import { useMemo } from 'react'
import { create } from 'zustand'
import { onSetting, readSetting, saveSetting } from '../../shared/settings'
import type { Column } from './RowList'

/** In pixels, by the name of the table and the column. A column that is not here has its usual width. */
type Widths = Record<string, number>
const SAVED = 'column-widths'
const LEAST = 32
const MOST = 1600
const KEPT = 400 // the columns of the samples have the names of signals, so there can be any number

export const clampWidth = (width: number) => Math.round(Math.min(Math.max(width, LEAST), MOST))
export const readWidths = (saved: unknown): Widths =>
  (saved && typeof saved === 'object' && !Array.isArray(saved)
    ? Object.fromEntries(Object.entries(saved).filter(([, x]) => typeof x === 'number' && Number.isFinite(x)).map(([key, x]) => [key, clampWidth(x as number)]))
    : {})

/** What the user has dragged, in every recording. */
export const useWidths = create<{ widths: Widths }>()(() => ({ widths: readWidths(readSetting(SAVED)) }))
onSetting(SAVED, () => useWidths.setState({ widths: readWidths(readSetting(SAVED)) }))

/**
 * The widths after a column was dragged. `now` are those on the screen. The flexible columns before it keep what they
 * have, otherwise its edge would not stay below the mouse. Those after it share the room that is left.
 */
export function dragged(widths: Widths, names: string[], columns: Pick<Column, 'width'>[], now: number[], at: number, width: number): Widths {
  const kept = columns.flatMap((c, i) => (i < at && c.width.startsWith('minmax') ? [[names[i]!, clampWidth(now[i]!)] as const] : []))
  const { [names[at]!]: _, ...others } = widths // the newest is last
  return { ...others, ...Object.fromEntries(kept), [names[at]!]: clampWidth(width) }
}

export interface Resizing { // what a `Border` needs
  drag: (now: number[], at: number, width: number) => void
  done: () => void
}

/** The columns with the widths of the user, and what changes them. */
export function useResized<C extends Pick<Column, 'width'>>(table: string, keys: string[], usual: C[]): { columns: C[]; resizing: Resizing } {
  const widths = useWidths((s) => s.widths)
  const names = useMemo(() => keys.map((key) => `${table}.${key}`), [table, keys])
  const columns = useMemo(() => usual.map((c, i) => (widths[names[i]!] === undefined ? c : { ...c, width: `${widths[names[i]!]}px` })), [usual, names, widths])
  const resizing = useMemo(() => ({
    drag: (now: number[], at: number, width: number) => useWidths.setState({ widths: dragged(useWidths.getState().widths, names, columns, now, at, width) }),
    done: saveWidths,
  }), [names, columns])
  return { columns, resizing }
}

const DETAILS = 'details' // the pane on the right of both lists
/** How wide the details are, or null for the usual width. */
export const useDetailsWidth = () => useWidths((s) => s.widths[DETAILS] ?? null)
export function setDetailsWidth(width: number | null) {
  const { [DETAILS]: _, ...others } = useWidths.getState().widths
  useWidths.setState({ widths: width === null ? others : { ...others, [DETAILS]: clampWidth(Math.max(width, 280)) } })
}
export const saveWidths = () => saveSetting(SAVED, Object.fromEntries(Object.entries(useWidths.getState().widths).slice(-KEPT)))

/** Back to the usual widths of a table. */
export function resetWidths(table: string) {
  const widths = Object.fromEntries(Object.entries(useWidths.getState().widths).filter(([name]) => !name.startsWith(`${table}.`)))
  useWidths.setState({ widths })
  saveWidths()
}
