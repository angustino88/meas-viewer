import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { Group, Measurement, SignalInfo } from '../../api/types'
import { nameOnly } from '../files/archive'
import { useLayout } from './shortcuts'
import { useWorkspace } from './store'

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

/** Which file is opened when several are put into one window: a bus log, because the trace, the bus health and the diagnostics are of the open file. */
export function mainFirst<T extends Pick<Measurement, 'format'>>(files: T[]): T[] {
  const main = files.find(isCanLog)
  return main ? [main, ...files.filter((f) => f !== main)] : files
}

/** The bus log and the measurement file of the same drive usually have one name. The key is a file, the value the other one. */
export function partners(files: Measurement[]): Map<string, Measurement> {
  const byName = new Map<string, Measurement[]>()
  for (const m of files) if (m.status === 'READY') {
    const key = `${m.workspace_id} ${nameOnly(m.filename).toLowerCase()}`
    byName.set(key, [...(byName.get(key) ?? []), m])
  }
  const pairs = [...byName.values()].filter((x) => x.length === 2 && isCanLog(x[0]!) !== isCanLog(x[1]!))
  return new Map(pairs.flatMap(([a, b]) => [[a!.id, b!], [b!.id, a!]]))
}

/** Puts a recording next to the open one, once its signals are known. */
export async function addRecording(id: string, offset = 0, letter?: string, stopped = () => false) {
  const [m] = await Promise.all([api.open(id), readGroups(id)])
  if (stopped()) return // another recording is open by now
  useWorkspace.getState().compare({ id, filename: m.filename, start_time_ns: m.start_time_ns, canLog: isCanLog(m), duration: m.duration_ns }, offset, letter)
}

type Clocked = { start_time_ns: string | null; canLog: boolean; duration?: number | null }
const LEAST_LONG = 60e9 // ns. As long is a file at least whose length is not known before a signal is read

/** Whether both were recorded at the same time, if the other one begins at `offset`. */
function overlap(open: Clocked, other: Clocked, offset: number): boolean {
  const known = Math.max(open.duration ?? 0, other.duration ?? 0, LEAST_LONG)
  return offset < (open.duration ?? known) && offset + (other.duration ?? known) > 0
}

/** Shows more recordings in the window of the open one, on its time axis: where they were in real time if they were recorded together, else with the same start. */
export async function addBeside(measurementId: string, ids: string[]) {
  const open = await queryClient.fetchQuery({ queryKey: ['measurement', measurementId], queryFn: () => api.open(measurementId), staleTime: Infinity })
  for (const id of ids) {
    if (useWorkspace.getState().compared.some((c) => c.id === id)) continue // as it was left
    await addRecording(id, 0, undefined, () => useLayout.getState().measurementId !== measurementId)
    const other = useWorkspace.getState().compared.find((c) => c.id === id)
    if (!other) return
    const mine = { start_time_ns: open.start_time_ns, canLog: isCanLog(open), duration: open.duration_ns }
    const real = realOffset(mine, other)
    if (typeof real === 'number' && real !== 0 && overlap(mine, other, real)) useWorkspace.getState().shift(id, real)
  }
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

const QUARTER = 900e9 // ns. All time zones are some of them from UTC
const ZONES = 14 * 4

/** CAN logs hold local time without a zone, the other files UTC. The zone is that of this PC, or the only one in which both were recorded together. */
function withZone(open: Clocked, other: Clocked, apart: number): number | string {
  const file = open.canLog ? other : open
  const sign = open.canLog ? 1 : -1 // the zone makes the time of the measurement file later
  const fits = (quarters: number) => overlap(open, other, apart + sign * quarters * QUARTER)
  const here = new Date(Number(BigInt(file.start_time_ns!) / 1_000_000n)).getTimezoneOffset() / -15
  const all = Array.from({ length: 2 * ZONES + 1 }, (_, i) => i - ZONES).filter(fits)
  const hours = all.filter((x) => x % 4 === 0)
  const found = all.includes(here) ? here : hours.length === 1 ? hours[0] : all.length === 1 ? all[0] : undefined
  if (found === undefined) return 'A bus log does not say its time zone, and the start times do not show how both files belong together.'
  return apart + sign * found * QUARTER
}

/** The offset that puts both recordings where they were in real time, or why there is none. */
export function realOffset(open: Clocked, other: Clocked): number | string {
  if (!open.start_time_ns || !other.start_time_ns) return 'One of the files does not say when it was recorded.'
  const offset = Number(BigInt(other.start_time_ns) - BigInt(open.start_time_ns))
  if (open.canLog !== other.canLog) return withZone(open, other, offset)
  return Math.abs(offset) > DAY ? 'There is more than a day between the two recordings.' : offset
}
