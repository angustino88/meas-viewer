import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { SeriesData } from '../../api/types'
import { useWorkspace } from './store'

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

/** Points per signal: two per pixel are enough for minimum and maximum. */
const pointsFor = (width: number) => Math.min(4000, Math.max(500, Math.ceil(width / 250) * 500))

export function useSeries(measurementId: string, ids: string[], width: number) {
  const view = useDebounced(useWorkspace((s) => s.view), 100)
  const setDuration = useWorkspace((s) => s.setDuration)
  const query = useQuery({
    queryKey: ['series', measurementId, ids, view?.start, view?.end, pointsFor(width)],
    queryFn: ({ signal }) =>
      api.signals(measurementId, { signal_ids: ids, start_ns: view?.start ?? null, end_ns: view?.end ?? null, max_points: pointsFor(width) }, signal),
    enabled: ids.length > 0 && width > 0,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
    refetchInterval: (q) => (q.state.data?.signals.some((s) => s.status === 'pending') ? 600 : false),
  })
  const duration = query.data?.duration_ns
  useEffect(() => { if (duration) setDuration(duration) }, [duration, setDuration])
  return query
}
