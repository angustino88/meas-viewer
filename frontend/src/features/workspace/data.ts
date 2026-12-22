import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { SeriesData } from '../../api/types'
import { useShallow } from 'zustand/react/shallow'
import { type Range, useWorkspace } from './store'

export function useDebounced<T>(value: T, delay: number): T {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), delay)
    return () => clearTimeout(timer)
  }, [value, delay])
  return settled
}

/** Latest drawn data of each signal, for the preview while a probe is dragged. */
export const drawn = new Map<string, SeriesData>()

/** Sample at or before t in the drawn (possibly reduced) data. Only for previews. */
export function previewValue(id: string, t: number): number | null | undefined {
  const data = drawn.get(id)
  if (!data?.t_ns.length || t < data.t_ns[0]! || t > data.t_ns.at(-1)!) return undefined
  let low = 0
  let high = data.t_ns.length - 1
  while (low < high) {
    const middle = (low + high + 1) >> 1
    if (data.t_ns[middle]! <= t) low = middle
    else high = middle - 1
  }
  return data.values[low]
}

/** The time range once it stands still. Does not render anything while it moves. */
export function useSettledView(): Range | null {
  const [view, setView] = useState(useWorkspace.getState().view)
  useEffect(() => {
    let timer = 0
    const follow = () => {
      clearTimeout(timer)
      timer = window.setTimeout(() => setView(useWorkspace.getState().view), 100)
    }
    follow()
    const stop = useWorkspace.subscribe((s, old) => { if (s.view !== old.view) follow() })
    return () => { stop(); clearTimeout(timer) }
  }, [])
  return view
}

/** Points per signal: two per pixel are enough for minimum and maximum. */
const pointsFor = (width: number) => Math.min(4000, Math.max(500, Math.ceil(width / 250) * 500))

export function useSeries(measurementId: string, ids: string[], width: number, wanted = true) {
  const view = useSettledView()
  const setDuration = useWorkspace((s) => s.setDuration)
  const query = useQuery({
    queryKey: ['series', measurementId, ids, view?.start, view?.end, pointsFor(width)],
    queryFn: ({ signal }) =>
      api.signals(measurementId, { signal_ids: ids, start_ns: view?.start ?? null, end_ns: view?.end ?? null, max_points: pointsFor(width) }, signal),
    enabled: wanted && ids.length > 0 && width > 0,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
    refetchInterval: (q) => (q.state.data?.signals.some((s) => s.status === 'pending') ? 600 : false),
  })
  const duration = query.data?.duration_ns
  useEffect(() => { if (duration) setDuration(duration) }, [duration, setDuration])
  return query
}

/** Exact values at both probes, and whether they already belong to the current positions. */
export function useProbeValues(measurementId: string, ids: string[]) {
  const { probes, dragging, method } = useWorkspace(useShallow(({ probes, dragging, method }) => ({ probes, dragging, method })))
  const settled = useDebounced(probes, 120)
  const query = useQuery({
    queryKey: ['probes', measurementId, ids, settled, method],
    queryFn: ({ signal }) => api.probes(measurementId, { signal_ids: ids, p1_ns: settled!.p1, p2_ns: settled!.p2, method }, signal),
    enabled: ids.length > 0 && !!settled && !dragging,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
    refetchInterval: (q) => (q.state.data?.signals.some((s) => s.status === 'pending') ? 700 : false),
  })
  const current = !dragging && settled === probes && !query.isPlaceholderData && !!query.data
  return { values: new Map(query.data?.signals.map((r) => [r.id, r])), current }
}

/** Statistics between the probes, from the original samples. */
export function useStatistics(measurementId: string, ids: string[]) {
  const { probes, dragging } = useWorkspace(useShallow(({ probes, dragging }) => ({ probes, dragging })))
  const settled = useDebounced(probes, 150)
  const query = useQuery({
    queryKey: ['statistics', measurementId, ids, settled],
    queryFn: ({ signal }) => api.statistics(measurementId, { signal_ids: ids, start_ns: settled!.p1, end_ns: settled!.p2 }, signal),
    enabled: ids.length > 0 && !!settled && !dragging,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
    refetchInterval: (q) => (q.state.data?.signals.some((s) => s.status === 'pending') ? 700 : false),
  })
  const current = !dragging && settled === probes && !query.isPlaceholderData
  return { values: new Map(query.data?.signals.map((r) => [r.id, r])), current }
}
