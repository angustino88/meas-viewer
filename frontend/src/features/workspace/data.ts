import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { Method, ProbeResult, SeriesData } from '../../api/types'
import { useShallow } from 'zustand/react/shallow'
import { type Compared, type PlottedSignal, type Range, useWorkspace } from './store'

export function useDebounced<T>(value: T, delay: number): T {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), delay)
    return () => clearTimeout(timer)
  }, [value, delay])
  return settled
}

/** Latest drawn data of each signal, for the preview while a probe moves. */
export const drawn = new Map<string, SeriesData>()

/** What a probe at t shows, from the drawn (possibly reduced) data, and the time it belongs to. Only for previews. */
export function previewSample(data: Pick<SeriesData, 't_ns' | 'values'>, t: number, method: Method): { t: number; value: number | null } | undefined {
  if (!data.t_ns.length || t < data.t_ns[0]! || t > data.t_ns.at(-1)!) return undefined
  let low = 0
  let high = data.t_ns.length - 1
  while (low < high) {
    const middle = (low + high + 1) >> 1
    if (data.t_ns[middle]! <= t) low = middle
    else high = middle - 1
  }
  const before = { t: data.t_ns[low]!, value: data.values[low]! }
  if (before.t === t || method === 'previous') return before
  if (method === 'exact') return undefined
  const after = { t: data.t_ns[low + 1]!, value: data.values[low + 1]! }
  if (method === 'nearest') return after.t - t < t - before.t ? after : before
  if (before.value === null || after.value === null) return { t, value: null }
  return { t, value: before.value + ((after.value - before.value) * (t - before.t)) / (after.t - before.t) }
}

export function previewValue(id: string, t: number): number | null | undefined {
  const data = drawn.get(id)
  return data && previewSample(data, t, useWorkspace.getState().method)?.value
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

/** The signals of one recording, and how far its times are moved in the graph. */
export interface Part { id: string; offset: number; ids: string[] }

/** Every recording is asked for its own signals. Signals outside the graph are of the open one. */
export function partsOf(measurementId: string, ids: string[], signals: Record<string, PlottedSignal>, compared: Compared[]): Part[] {
  return [{ id: measurementId, offset: 0 }, ...compared]
    .map(({ id, offset }) => ({ id, offset, ids: ids.filter((x) => (signals[x]?.recording ?? measurementId) === id) }))
    .filter((part) => part.ids.length > 0)
}

function useParts(measurementId: string, ids: string[]): Part[] {
  const compared = useWorkspace((s) => s.compared)
  return partsOf(measurementId, ids, useWorkspace.getState().signals, compared)
}

interface Failed { id: string; status: 'failed'; error: string }

/** One answer from all recordings. A recording that fails does not take the others with it. */
export async function askAll<T>(parts: Part[], ask: (part: Part) => Promise<T[]>): Promise<(T | Failed)[]> {
  if (parts.length === 1) return ask(parts[0]!)
  const answers = await Promise.allSettled(parts.map(ask))
  const reasons = answers.flatMap((a) => (a.status === 'rejected' ? [a.reason as Error] : []))
  if (reasons.length === parts.length) throw reasons[0]
  return answers.flatMap((a, i): (T | Failed)[] =>
    a.status === 'fulfilled' ? a.value : parts[i]!.ids.map((id) => ({ id, status: 'failed', error: (a.reason as Error).message })))
}

const later = (t: number | null, offset: number) => (t === null ? null : t + offset)
const moveProbe = (r: ProbeResult, offset: number): ProbeResult => {
  if (r.status !== 'ready' || !offset) return r
  const [p1, p2] = [r.p1, r.p2].map((p) => ({ ...p, sample_t_ns: later(p.sample_t_ns, offset), next_t_ns: later(p.next_t_ns, offset) }))
  return { ...r, p1: p1!, p2: p2! }
}

/** Curves of any recording, in the time of the graph. */
export async function readSeries(parts: Part[], range: Range | null, max_points: number, abort?: AbortSignal) {
  const durations: Record<string, number | null> = {}
  const offsets = Object.fromEntries(parts.map((p) => [p.id, p.offset])) // of these times
  const signals = await askAll(parts, async ({ id, offset, ids }) => {
    const answer = await api.signals(id, { signal_ids: ids, start_ns: range && range.start - offset, end_ns: range && range.end - offset, max_points }, abort)
    durations[id] = answer.duration_ns
    return offset ? answer.signals.map((s) => (s.status === 'ready' ? moveSeries(s, offset) : s)) : answer.signals
  })
  return { durations, offsets, signals }
}

/** The same curve at another place, while a recording is moved and the server has not answered yet. */
export const moveSeries = (s: SeriesData, by: number): SeriesData =>
  by ? { ...s, t_ns: s.t_ns.map((t) => t + by), first_ns: later(s.first_ns, by), last_ns: later(s.last_ns, by) } : s

/** Points per signal: two per pixel are enough for minimum and maximum. */
const pointsFor = (width: number) => Math.min(4000, Math.max(500, Math.ceil(width / 250) * 500))

export function useSeries(measurementId: string, ids: string[], width: number, wanted = true) {
  const view = useSettledView()
  const parts = useParts(measurementId, ids)
  const query = useQuery({
    queryKey: ['series', measurementId, parts, view?.start, view?.end, pointsFor(width)],
    queryFn: ({ signal }) => readSeries(parts, view, pointsFor(width), signal),
    enabled: wanted && ids.length > 0 && width > 0,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
    refetchInterval: (q) => (q.state.data?.signals.some((s) => s.status === 'pending') ? 600 : false),
  })
  const durations = query.data?.durations
  useEffect(() => {
    const { setDuration } = useWorkspace.getState()
    for (const [id, ns] of Object.entries(durations ?? {})) if (ns) setDuration(ns, id === measurementId ? undefined : id)
  }, [durations, measurementId])
  return query
}

/** Exact values at both probes, and whether they already belong to the current positions. A probe that is held still gets them too. */
export function useProbeValues(measurementId: string, ids: string[]) {
  const { probes, method } = useWorkspace(useShallow(({ probes, method }) => ({ probes, method })))
  const settled = useDebounced(probes, 120)
  const parts = useParts(measurementId, ids)
  const query = useQuery({
    queryKey: ['probes', measurementId, parts, settled, method],
    queryFn: async ({ signal }) => ({
      signals: await askAll(parts, async ({ id, offset, ids }) => {
        const answer = await api.probes(id, { signal_ids: ids, p1_ns: settled!.p1 - offset, p2_ns: settled!.p2 - offset, method }, signal)
        return answer.signals.map((r) => moveProbe(r, offset))
      }),
    }),
    enabled: ids.length > 0 && !!settled,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
    refetchInterval: (q) => (q.state.data?.signals.some((s) => s.status === 'pending') ? 700 : false),
  })
  const current = settled === probes && !query.isPlaceholderData && !!query.data
  return { values: new Map(query.data?.signals.map((r) => [r.id, r])), current }
}

/** Statistics between the probes, from the original samples. */
export function useStatistics(measurementId: string, ids: string[]) {
  const { probes, dragging } = useWorkspace(useShallow(({ probes, dragging }) => ({ probes, dragging })))
  const settled = useDebounced(probes, 150)
  const parts = useParts(measurementId, ids)
  const query = useQuery({
    queryKey: ['statistics', measurementId, parts, settled],
    queryFn: async ({ signal }) => ({
      signals: await askAll(parts, async ({ id, offset, ids }) =>
        (await api.statistics(id, { signal_ids: ids, start_ns: settled!.p1 - offset, end_ns: settled!.p2 - offset }, signal)).signals),
    }),
    enabled: ids.length > 0 && !!settled && !dragging,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
    refetchInterval: (q) => (q.state.data?.signals.some((s) => s.status === 'pending') ? 700 : false),
  })
  const current = !dragging && settled === probes && !query.isPlaceholderData
  return { values: new Map(query.data?.signals.map((r) => [r.id, r])), current }
}
