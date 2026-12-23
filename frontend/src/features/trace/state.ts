import { create } from 'zustand'
import type { TraceFilter, TraceSort } from '../../api/types'

export const NO_FILTER: TraceFilter = { channel: null, direction: null, errorsOnly: false, search: '', messages: null, data: '', changed: '' }

/** What the user has chosen in the CAN trace. It is saved with the recording and with a display. */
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
export const resetTrace = () => useTrace.setState(initial)

export const changeFilter = (patch: Partial<TraceFilter>) => useTrace.setState((s) => ({ filter: { ...s.filter, ...patch } }))
export const changeSorting = (patch: Partial<TraceState['sorting']>) => useTrace.setState((s) => ({ sorting: { ...s.sorting, ...patch } }))
