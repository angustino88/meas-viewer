import { create } from 'zustand'
import type { TraceFilter, TraceSort } from '../../api/types'

export const NO_FILTER: TraceFilter = { channel: null, direction: null, errorsOnly: false, search: '', messages: null, data: '', changed: '' }
/** How many of the filters in the menu of the button Filter are set. In fixed position, a row stays when its data does not change. */
export const filtersSet = ({ direction, errorsOnly, changed }: TraceFilter, fixed: boolean) => [direction, errorsOnly, !fixed && changed].filter(Boolean).length

/** What the user has chosen in the trace. It is saved with the recording and with a display. */
export interface TraceState {
  fixed: boolean // one row per identifier instead of every frame
  filter: TraceFilter // `data` stays empty here, see `typed`
  typed: string // bytes to find
  onlyFound: boolean
  sorting: Record<'all' | 'fixed', TraceSort>
  follow: boolean // the probe
}
const initial: TraceState = { fixed: false, filter: NO_FILTER, typed: '', onlyFound: false, sorting: { all: null, fixed: null }, follow: true }

export const useTrace = create<TraceState>()(() => initial)
export const resetTrace = () => { useTrace.setState(initial); useTracePlace.setState({ place: NOWHERE, wanted: null }) }

/** Where the user is in the trace. It is not saved, but people in a session see the same rows. */
export interface TracePlace {
  middle: number | null // the row to show in the middle: the one that was clicked, or that was scrolled there. The panel has another height in every window
  selected: { row: number; frame: number } | null
  open: number[] // frames that show their signals
  // In fixed position, where a row is the text of `rowOf`:
  time: number | null // without the link to the probe. null: the end of the recording
  fixedRow: string | null // the selected one
  fixedOpen: string[]
}
export const MOST_OPEN = 200
const NOWHERE: TracePlace = { middle: null, selected: null, open: [], time: null, fixedRow: null, fixedOpen: [] }

/** `wanted`: the trace still has to go there. */
export const useTracePlace = create<{ place: TracePlace; wanted: TracePlace | null }>()(() => ({ place: NOWHERE, wanted: null }))
export const changePlace = (patch: Partial<TracePlace>) => useTracePlace.setState((s) => ({ place: { ...s.place, ...patch } }))
/** Opens what is closed, and closes what is open. */
export const toggled = <T,>(open: T[], one: T) => (open.includes(one) ? open.filter((x) => x !== one) : [...open, one].slice(-MOST_OPEN))

export const changeFilter = (patch: Partial<TraceFilter>) => useTrace.setState((s) => ({ filter: { ...s.filter, ...patch } }))
export const changeSorting = (patch: Partial<TraceState['sorting']>) => useTrace.setState((s) => ({ sorting: { ...s.sorting, ...patch } }))
