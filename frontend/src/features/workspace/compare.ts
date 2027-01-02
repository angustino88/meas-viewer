import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { Aligned, Group, Measurement, SignalInfo } from '../../api/types'
import { formatSeconds, zoneAt } from '../../shared/format'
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

/** A file of a bus logger, with local time. An MF4 file can have frames too, see `frame_count`, but its time is UTC. */
export const isCanLog = (m: Pick<Measurement, 'format'>) => m.format === 'blf' || m.format === 'asc'

/** Minutes that are missing in the start of a recording until it is local time, as in a bus log. */
export const zoneOf = (m: Pick<Measurement, 'format' | 'start_time_ns'>) => (isCanLog(m) || !m.start_time_ns ? 0 : zoneAt(m.start_time_ns))

/** When it began, as a bus log would say it: the trace shows this time as it is. */
export const localStart = (m: Pick<Measurement, 'format' | 'start_time_ns'>) => m.start_time_ns && String(BigInt(m.start_time_ns) + BigInt(zoneOf(m)) * 60_000_000_000n)

/** Which file is opened when several are put into one window: a bus log, because the trace, the bus health and the diagnostics are of the open file. */
export function mainFirst<T extends Pick<Measurement, 'format'> & Partial<Pick<Measurement, 'frame_count'>>>(files: T[]): T[] {
  const main = files.find(isCanLog) ?? files.find((f) => f.frame_count)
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
  useWorkspace.getState().compare({ id, filename: m.filename, start_time_ns: m.start_time_ns, canLog: isCanLog(m), frames: !!m.frame_count, duration: m.duration_ns }, offset, letter)
  readBegin(id).then((first) => useWorkspace.getState().setFirst(id, first), () => {}) // without it, the graph also shows the time before
}

type Clocked = { start_time_ns: string | null; canLog: boolean; duration?: number | null; first?: number }
const LEAST_LONG = 60e9 // ns. As long is a file at least whose length is not known before a signal is read
const DATED = 1e18 // ns. A time axis that begins later than that, in 2001, does not count from the start: it has the date
const ABOUT_ZERO = 1e9 // ns. The first sample is seldom at exactly 0

/** Where a recording begins in its own time. A bus log always counts from its start, also when the first frame comes later. */
const startsAt = (x: Clocked) => (x.canLog || (x.first ?? 0) < ABOUT_ZERO ? 0 : x.first!)

/** The offset with which both recordings begin together. */
export const sameStart = (open: Clocked, other: Clocked) => startsAt(open) - startsAt(other)

/** Whether both were recorded at the same time, if the other one is moved by `offset`. */
function overlap(open: Clocked, other: Clocked, offset: number): boolean {
  const lengthOf = (x: Clocked) => (x.duration ? x.duration - startsAt(x) : 0)
  const known = Math.max(lengthOf(open), lengthOf(other), LEAST_LONG)
  const apart = offset - sameStart(open, other)
  return apart < (lengthOf(open) || known) && apart + (lengthOf(other) || known) > 0
}

const wait = (ms: number) => new Promise((done) => setTimeout(done, ms))

/** When the first sample of a recording is. The server may have to read the file for it. */
export const readBegin = (id: string): Promise<number> => queryClient.fetchQuery({
  queryKey: ['begin', id], staleTime: Infinity, retry: 1,
  queryFn: async () => {
    for (;;) {
      const { status, begin_ns } = await api.begin(id)
      if (status === 'ready') return begin_ns ?? 0
      await wait(700)
    }
  },
})

const PAIRS = 8 // the server takes no more

/** Signals of the open recording and of another one that are drawn in one lane, because they show the same although their names differ. */
export function drawnTogether(recording: string): [string, string][] {
  const { panes, signals } = useWorkspace.getState()
  const unit = (s: SignalInfo) => s.unit.trim().toLowerCase()
  return panes.flatMap((pane) => {
    const here = pane.signals.map((id) => signals[id]!).filter((s) => s.kind === 'numeric')
    const [mine, others] = [here.filter((s) => !s.recording), here.filter((s) => s.recording === recording)]
    const only = mine.length === 1 && others.length === 1
    return mine.flatMap((a) => others.filter((b) => only || a.name === b.name || (unit(a) && unit(a) === unit(b))).map((b): [string, string] => [a.id, b.id]))
  }).slice(0, PAIRS)
}

/** Finds the place of another recording with the signals that are in both. Fails with a message when there is none, or more than one. */
export async function findPlace(measurementId: string, recording: string): Promise<Aligned> {
  const pairs = drawnTogether(recording)
  for (;;) {
    const found = await api.align(measurementId, recording, pairs)
    if (found.status === 'ready') return found
    await wait(700)
  }
}

/** What the curves have in common, for the user: “VehicleSpeed and 2 more” */
export function namesOf({ signals }: Aligned): string {
  const [first, ...more] = signals
  return first ? `${first.a}${more.length ? ` and ${more.length} more` : ''}` : ''
}

const clocked = (m: Measurement): Clocked => ({ start_time_ns: m.start_time_ns, canLog: isCanLog(m), duration: m.duration_ns })

/** Shows more recordings in the window of the open one, on its time axis: where they were in real time if they were recorded together, else with the same start. */
export async function addBeside(measurementId: string, ids: string[]) {
  const open = await queryClient.fetchQuery({ queryKey: ['measurement', measurementId], queryFn: () => api.open(measurementId), staleTime: Infinity })
  for (const id of ids) {
    if (useWorkspace.getState().compared.some((c) => c.id === id)) continue // as it was left
    await addRecording(id, 0, undefined, () => useLayout.getState().measurementId !== measurementId)
    const other = useWorkspace.getState().compared.find((c) => c.id === id)
    if (!other) return
    const real = realOffset(clocked(open), other)
    const offset = typeof real === 'number' && overlap(clocked(open), other, real) ? real : 0
    if (offset) useWorkspace.getState().shift(id, offset)
    void settle(open, id, offset).catch(() => {}) // it stays there, and can be moved
  }
}

/** Puts a recording into its place once it is known when the first samples are, unless somebody was faster. Files that begin at 0 stay where they are. */
async function settle(open: Measurement, id: string, offset: number) {
  const [first] = await Promise.all([readBegin(open.id), readBegin(id)])
  const untouched = () => {
    const other = useWorkspace.getState().compared.find((c) => c.id === id)
    return useLayout.getState().measurementId === open.id && other?.offset === offset ? { ...other, first: queryClient.getQueryData<number>(['begin', id]) } : null
  }
  const other = untouched()
  if (!other) return
  const mine = { ...clocked(open), first }
  const real = realOffset(mine, other)
  if (typeof real === 'number' && overlap(mine, other, real)) return void useWorkspace.getState().shift(id, real)
  const { shift } = useWorkspace.getState()
  const start = sameStart(mine, other)
  // The clocks do not say it. A bus log and a measurement file are mostly of one drive, so their signals can.
  const found = start || mine.canLog !== other.canLog ? await findPlace(open.id, id).catch(() => null) : null
  if (!untouched()) return
  shift(id, found ? found.offset_ns : start)
  if (found) useLayout.setState({ notice: `${other.filename} was moved by ${formatSeconds(found.offset_ns, 3)} s to fit ${namesOf(found)}, because the clocks do not say where it belongs.` })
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
  const here = new Date(Number((zeroOf(file)! + BigInt(startsAt(file))) / 1_000_000n)).getTimezoneOffset() / -15
  const all = Array.from({ length: 2 * ZONES + 1 }, (_, i) => i - ZONES).filter(fits)
  const hours = all.filter((x) => x % 4 === 0)
  const found = all.includes(here) ? here : hours.length === 1 ? hours[0] : all.length === 1 ? all[0] : undefined
  if (found === undefined) return 'A bus log does not say its time zone, and the start times do not show how both files belong together.'
  return apart + sign * found * QUARTER
}

/** The date at which the time of a recording is 0. */
const zeroOf = (x: Clocked) => (startsAt(x) > DATED ? 0n : x.start_time_ns ? BigInt(x.start_time_ns) : null)

/** The offset that puts both recordings where they were in real time, or why there is none. */
export function realOffset(open: Clocked, other: Clocked): number | string {
  const [here, there] = [zeroOf(open), zeroOf(other)]
  if (here === null || there === null) return 'One of the files does not say when it was recorded.'
  const offset = Number(there - here)
  if (open.canLog !== other.canLog) return withZone(open, other, offset)
  return Math.abs(offset - sameStart(open, other)) > DAY ? 'There is more than a day between the two recordings.' : offset
}
