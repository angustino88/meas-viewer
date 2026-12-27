import { useMemo } from 'react'
import { create } from 'zustand'
import { onSetting, readSetting, saveSetting } from '../../shared/settings'
import type { Column } from './RowList'

/** In pixels, by the name of the table and the column. A column that is not here has its usual width. */
type Widths = Record<string, number>
const SAVED = 'diagnostic-widths'
const LEAST = 32
const MOST = 1600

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
export function dragged(widths: Widths, names: string[], columns: Column[], now: number[], at: number, width: number): Widths {
  const kept = columns.flatMap((c, i) => (i < at && c.width.includes('fr') ? [[names[i]!, clampWidth(now[i]!)] as const] : []))
  return { ...widths, ...Object.fromEntries(kept), [names[at]!]: clampWidth(width) }
}

export interface Resizing {
  drag: (now: number[], at: number, width: number) => void
  done: () => void
}

/** The columns with the widths of the user, and what changes them. */
export function useResized(table: string, keys: string[], usual: Column[]): { columns: Column[]; resizing: Resizing } {
  const widths = useWidths((s) => s.widths)
  const names = useMemo(() => keys.map((key) => `${table}.${key}`), [table, keys])
  const columns = useMemo(() => usual.map((c, i) => (widths[names[i]!] === undefined ? c : { ...c, width: `${widths[names[i]!]}px` })), [usual, names, widths])
  const resizing = useMemo(() => ({
    drag: (now: number[], at: number, width: number) => useWidths.setState({ widths: dragged(useWidths.getState().widths, names, columns, now, at, width) }),
    done: () => saveSetting(SAVED, useWidths.getState().widths),
  }), [names, columns])
  return { columns, resizing }
}

/** Back to the usual widths of a table. */
export function resetWidths(table: string) {
  const widths = Object.fromEntries(Object.entries(useWidths.getState().widths).filter(([name]) => !name.startsWith(`${table}.`)))
  useWidths.setState({ widths })
  saveSetting(SAVED, widths)
}
