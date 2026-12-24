import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { Group, Measurement, SignalInfo } from '../../api/types'
import { type Compared, useWorkspace } from './store'

/** The signals of one recording. For the open one, `recording` and `letter` are null. */
export interface Source { recording: string | null; letter: string | null; groups: Group[] }
export interface Found { signal: SignalInfo; group: Group }

const groupsOf = (id: string) => queryClient.getQueryData<Group[]>(['channels', id]) ?? []
export const readGroups = (id: string) => queryClient.fetchQuery({ queryKey: ['channels', id], queryFn: () => api.channels(id), staleTime: Infinity })

export const comparedSources = (): Source[] => useWorkspace.getState().compared.map((c) => ({ recording: c.id, letter: c.letter, groups: groupsOf(c.id) }))

const indexes = new WeakMap<Group[], Map<string, Found>>()

/** The signals of a recording by their IDs. Only made once, because it can have 500,000 of them. */
export function signalsOf(groups: Group[]): Map<string, Found> {
  let index = indexes.get(groups)
  if (!index) {
    index = new Map()
    for (const group of groups) for (const signal of group.signals) index.set(signal.id, { signal, group })
    indexes.set(groups, index)
  }
  return index
}

export const usable = (signal: SignalInfo, group: Group) => signal.kind === 'numeric' && group.sample_count > 0

/** What a signal is called outside of its recording. IDs are different in every recording. */
export interface SignalRef { name: string; group: string; source: string }

/** The signal in this recording. Another group is fine as long as the name is unique. */
export function findSignal(ref: SignalRef, groups: Group[]): Found | null {
  const same = groups.flatMap((group) => group.signals.filter((s) => s.name === ref.name && usable(s, group)).map((signal) => ({ signal, group })))
  const inGroup = same.filter((x) => x.group.name === ref.group)
  return inGroup.find((x) => x.group.source === ref.source) ?? inGroup[0] ?? (same.length === 1 ? same[0]! : null)
}

export const isCanLog = (m: Pick<Measurement, 'format'>) => m.format === 'blf' || m.format === 'asc'

/** Puts a recording next to the open one, once its signals are known. */
export async function addRecording(id: string, offset = 0, letter?: string, stopped = () => false) {
  const [m] = await Promise.all([api.open(id), readGroups(id)])
  if (stopped()) return // another recording is open by now
  useWorkspace.getState().compare({ id, filename: m.filename, start_time_ns: m.start_time_ns, canLog: isCanLog(m), duration: m.duration_ns }, offset, letter)
}

/** Draws the signals of the open recording from another one too, each in the same lane. Returns how many. */
export function drawSame(measurementId: string, recording: string): number {
  const groups = groupsOf(recording)
  const sources = new Map(groupsOf(measurementId).map((g) => [g.id, g.source]))
  const { panes, signals, addMany } = useWorkspace.getState()
  const drawn = new Set(Object.keys(signals))
  let count = 0
  for (const pane of panes) {
    const items = pane.signals.map((id) => signals[id]!).filter((s) => !s.recording).flatMap((s) => {
      const found = findSignal({ name: s.name, group: s.group, source: sources.get(s.groupId) ?? '' }, groups)
      if (!found || drawn.has(found.signal.id)) return []
      drawn.add(found.signal.id)
      return [{ ...found, recording }]
    })
    if (items.length) addMany(items, pane.id)
    count += items.length
  }
  return count
}

/** Where the signals of the graph come from, when they are dropped on a lane. */
export function findDragged(ids: Set<string>, measurementId: string): (Found & { recording: string | null })[] {
  const sources = [{ recording: null, groups: groupsOf(measurementId) }, ...comparedSources()]
  return sources.flatMap(({ recording, groups }) => groups.flatMap((group) => group.signals.filter((s) => ids.has(s.id)).map((signal) => ({ signal, group, recording }))))
}

const DAY = 86_400e9 // ns

/** The offset that puts both recordings where they were in real time, or why there is none. */
export function realOffset(open: { start_time_ns: string | null; canLog: boolean }, other: Pick<Compared, 'start_time_ns' | 'canLog'>): number | string {
  if (!open.start_time_ns || !other.start_time_ns) return 'One of the files does not say when it was recorded.'
  // CAN logs hold local time without a zone, the other files UTC.
  if (open.canLog !== other.canLog) return 'The start times of a bus log and a measurement file cannot be compared.'
  const offset = Number(BigInt(other.start_time_ns) - BigInt(open.start_time_ns))
  return Math.abs(offset) > DAY ? 'There is more than a day between the two recordings.' : offset
}
