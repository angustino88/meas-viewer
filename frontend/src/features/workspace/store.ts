import { create } from 'zustand'
import type { Group, Method, SignalInfo } from '../../api/types'
import { DEFAULT_STYLE, savedStyle, type SavedStyle, saveStyles, type SignalStyle } from './style'
import { onlyPart } from './where'

export interface PlottedSignal extends SignalInfo {
  group: string
  groupId: string
  recording: string | null // null: the open recording, else the ID of one it is compared with
  color: number // palette slot, stays with the signal
  style: SignalStyle
  visible: boolean
}
/** One lane of the graph. `weight` is its share of the height. */
export interface Pane { id: string; signals: string[]; weight: number }
export interface Range { start: number; end: number }
/** Another recording in the same graph. All times of the graph are those of the open recording. */
export interface Compared {
  id: string
  letter: string // the open recording is A
  filename: string
  start_time_ns: string | null
  canLog: boolean // a file of a bus logger, which has local time
  frames: boolean
  duration: number | null // its last time
  first?: number // its first time, once it is known. Some files do not count from 0
  offset: number // time in the graph = time in this recording + offset
}
/** Signals that were removed from the graph together, and what they stood in. */
export interface Removed { signals: PlottedSignal[]; panes: Pane[]; yRanges: Scaling['yRanges']; bands: Scaling['bands'] }
export type ProbeName = 'p1' | 'p2'
/** How many probes are switched on: none, P1, or P1 and P2. */
export type ProbeCount = 0 | 1 | 2
export const PROBES: ProbeName[] = ['p1', 'p2'] // `slice(0, probeCount)` are those that are on
export type AxisMode = 'x' | 'y' | 'xy' // the axes that zoom, fit and home work on
/** Everything that zooming changes. Undo and home put it back. */
export interface Scaling {
  view: Range | null // null: everything
  yRanges: Record<string, [number, number]> // set by hand, by yKey()
  bands: Record<string, string[]> // by lane: signals stacked on top of each other
}

export const COLORS = 8
export const MOST_SIGNALS = 500 // the server answers for this many at once
export const LETTERS = ['B', 'C', 'D'] // of the recordings to compare with

interface WorkspaceState extends Scaling {
  most: number // signals that this person can see at once. It belongs to the person, so `reset` keeps it
  refused: number // how often more were wanted
  signals: Record<string, PlottedSignal>
  panes: Pane[]
  duration: number | null // of the open recording
  compared: Compared[]
  full: Range | null // from the start of the first recording to the end of the last one
  probes: Record<ProbeName, number> | null // a probe that is off keeps its place
  probeCount: ProbeCount
  activeProbe: ProbeName
  dragging: boolean
  method: Method
  active: string | null // the signal selected last
  selected: string[] // all selected signals, including the active one
  axisMode: AxisMode
  single: boolean // zoom, fit and home change only the Y axes of the selected signals
  show: 'all' | 'color' | 'only' // selected signals: as all others, in color, or only them
  yAxis: boolean
  history: Scaling[] // for "back"
  home: Scaling | null
  spans: Record<string, Range> // where the drawn signals have data
  seeking: boolean // the view goes to the data by itself, until somebody changes it
  removed: Removed[] // for `restore`
  samples: boolean // show sample points and their details

  reset: () => void
  setDuration: (ns: number, recording?: string) => void
  compare: (recording: Omit<Compared, 'letter' | 'offset'>, offset?: number, letter?: string) => void
  shift: (recording: string, offset: number) => void
  setFirst: (recording: string, first: number) => void
  uncompare: (recording: string) => void
  setView: (view: Range) => void
  setSpans: (spans: Record<string, Range>) => void
  fit: () => void
  back: () => void
  select: (id: string | null, add?: boolean) => void
  selectTo: (id: string) => void
  selectAll: () => void
  invertSelection: () => void
  rescale: (to: Partial<Scaling>) => void // one command, one step back
  adjust: (to: Partial<Scaling>) => void // part of a gesture
  setY: (key: string, range: [number, number] | null) => void
  toggleSamples: () => void
  resizePane: (id: string, weight: number) => void
  zoom: (factor: number, at?: number) => void
  setProbe: (name: ProbeName, ns: number, dragging?: boolean) => void
  setActiveProbe: (name: ProbeName) => void
  setProbeCount: (count: ProbeCount) => void
  showProbe: () => void
  setMethod: (method: Method) => void
  add: (signal: SignalInfo, group: Group, paneId?: string, recording?: string | null) => void
  addMany: (items: { signal: SignalInfo; group: Group; recording?: string | null }[], paneId?: string) => void
  remove: (...ids: string[]) => void // together, for one step back
  restore: () => void
  clear: () => void
  removeSelected: () => void
  reorder: (by: -1 | 1) => void
  selectNext: (by: -1 | 1) => void
  pan: (part: number) => void
  removeGroups: (existing: Set<string>) => void
  refresh: (groups: Group[]) => void
  setVisible: (ids: string[], visible: boolean) => void
  setStyle: (ids: string[], change: SavedStyle | null) => void // null: as at the beginning
  move: (ids: string[], paneId: string | null) => void
  swapPanes: (a: string, b: string) => void
  stack: () => void
  overlay: () => void
}

const MIN_SPAN = 100 // ns
let nextPane = 1
export const newPane = (signals: string[], weight = 1): Pane => ({ id: `pane-${nextPane++}`, signals, weight })

const NONE: ReadonlySet<string> = new Set()
let known: { panes: Pane[]; most: number; locked: ReadonlySet<string> } = { panes: [], most: 0, locked: NONE }
/**
 * Signals beyond those that this person can see at once. They only come from others: with a display, a link or a live session.
 * They stay in their lanes, so that nothing of it is lost, but nothing is read for them. The first ones are free.
 */
export function lockedIn({ panes, most }: { panes: Pane[]; most: number }): ReadonlySet<string> {
  if (known.panes !== panes || known.most !== most) {
    const ids = panes.flatMap((p) => p.signals)
    known = { panes, most, locked: ids.length > most ? new Set(ids.slice(most)) : NONE }
  }
  return known.locked
}

type Lanes = Pick<WorkspaceState, 'panes' | 'signals' | 'most'>
/** Whether a lane draws nothing, because nothing of it is ticked in the legend, or all of it is locked. */
export const isResting = (pane: Pane, s: Lanes) => pane.signals.every((id) => !s.signals[id]!.visible || lockedIn(s).has(id))
/** The lanes as they stand on the screen: those that draw nothing come last, so that the others are together. */
export const lanesInOrder = (s: Lanes) => [...s.panes.filter((p) => !isResting(p, s)), ...s.panes.filter((p) => isResting(p, s))]
const withoutEmpty = (panes: Pane[]) => panes.filter((p) => p.signals.length)

const initial = {
  signals: {}, panes: [], duration: null, compared: [], full: null, view: null, probes: null,
  probeCount: 1 as const, activeProbe: 'p1' as const, dragging: false, method: 'previous' as const,
  active: null, selected: [], yRanges: {}, bands: {}, history: [], home: null, spans: {}, seeking: true, removed: [], samples: true,
  axisMode: 'xy' as const, single: false, show: 'all' as const, yAxis: true,
}

/** Keep a range inside the recording without changing its length when possible. */
export function clampRange(range: Range, full: Range): Range {
  const length = Math.min(Math.max(Math.round(range.end - range.start), MIN_SPAN), full.end - full.start)
  const start = Math.round(Math.min(Math.max(range.start, full.start), full.end - length))
  return { start, end: start + length }
}

/** The palette slot with the fewest signals, so existing signals never change color. */
export function pickColor(signals: PlottedSignal[]): Pick<PlottedSignal, 'color' | 'style'> {
  const used = Array<number>(COLORS * 2).fill(0)
  for (const s of signals) if (!s.style.custom) used[s.color + (s.style.line === 'solid' ? 0 : COLORS)]!++
  const slot = used.indexOf(Math.min(...used))
  return { color: slot % COLORS, style: { ...DEFAULT_STYLE, line: slot < COLORS ? 'solid' : 'dash' } }
}

/** A signal new in the graph: with a free color, or with what the user has set for this name. */
function plot(signal: SignalInfo, group: Group, others: PlottedSignal[], recording: string | null = null): PlottedSignal {
  const free = pickColor(others)
  const saved = savedStyle(signal.name)
  // The same signal of two recordings must not have the same color.
  const { color = free.color, ...style } = recording ? { ...saved, color: free.color, custom: null, line: free.style.line } : saved
  return { ...signal, group: group.name, groupId: group.id, recording, visible: true, color, style: { ...free.style, ...style } }
}

const clamp = (t: number, { start, end }: Range) => Math.round(Math.min(Math.max(t, start), end))

/** Whoever moves or chooses a probe wants to see it. */
const withProbe = (count: ProbeCount, name: ProbeName): ProbeCount => (name === 'p2' ? 2 : count || 1)

/** New lengths or offsets change the whole time, and keep the view and the probes inside it. */
function lay(s: WorkspaceState, change: Partial<Pick<WorkspaceState, 'duration' | 'compared'>>): Partial<WorkspaceState> {
  const { duration, compared } = { ...s, ...change }
  const spans = compared.flatMap((c) => (c.duration === null ? [] : [{ start: c.offset + Math.min(c.first ?? 0, c.duration - MIN_SPAN), end: c.offset + c.duration }]))
  if (duration !== null) spans.push({ start: 0, end: duration })
  if (!spans.length) return change
  const full = { start: Math.min(...spans.map((x) => x.start)), end: Math.max(...spans.map((x) => x.end)) }
  const wholeShown = !s.view || same(s.view, s.full)
  return {
    ...change, full,
    view: wholeShown ? full : clampRange(s.view!, full),
    probes: s.probes ? { p1: clamp(s.probes.p1, full), p2: clamp(s.probes.p2, full) }
      : usualProbes(full),
  }
}

export const yKey = (paneId: string, scale: string) => `${paneId}|${scale}`

const GESTURE = 500 // ms
let lastChange = 0

const same = (a: Range | null, b: Range | null) => a === b || (!!a && !!b && a.start === b.start && a.end === b.end)

/** Changes the scaling and remembers the old one. One wheel or drag gesture is one step back. */
function change(s: WorkspaceState, to: Partial<Scaling & { seeking: boolean }>): Partial<WorkspaceState> {
  if ('view' in to && same(to.view!, s.view) && !to.yRanges && !to.bands) return {}
  const now = Date.now()
  const remember = s.view && now - lastChange > GESTURE
  lastChange = now
  if ('view' in to) to = { ...to, seeking: false }
  return remember ? { ...to, history: [...s.history.slice(-49), { view: s.view, yRanges: s.yRanges, bands: s.bands }] } : to
}

const usualProbes = ({ start, end }: Range) => ({ p1: Math.round(start + (end - start) * 0.25), p2: Math.round(start + (end - start) * 0.75) })

/** Shows the part of the recording with data, when it is so short that nobody would find it. One step back shows everything. */
function seek(s: WorkspaceState): Partial<WorkspaceState> {
  if (!s.seeking || !s.full || !s.view) return {}
  const part = onlyPart(Object.keys(s.signals).flatMap((id) => s.spans[id] ?? []), s.full)
  if (!part) return {}
  const view = clampRange(part, s.full)
  const [old, usual] = [s.probes, usualProbes(s.view)]
  return {
    view,
    // Probes that nobody has moved come along.
    ...(old?.p1 === usual.p1 && old.p2 === usual.p2 && { probes: usualProbes(view) }),
    ...(same(s.view, s.full) && { history: [...s.history, { view: s.view, yRanges: s.yRanges, bands: s.bands }] }),
  }
}

/** The part of the state that knows signals, after some of them are gone. */
function without(s: WorkspaceState, gone: (id: string) => boolean): Partial<WorkspaceState> {
  const selected = s.selected.filter((id) => !gone(id))
  return {
    signals: Object.fromEntries(Object.entries(s.signals).filter(([id]) => !gone(id))),
    panes: withoutEmpty(s.panes.map((p) => ({ ...p, signals: p.signals.filter((id) => !gone(id)) }))),
    selected,
    active: s.active && gone(s.active) ? selected.at(-1) ?? null : s.active,
  }
}

/** The same for a command of the user, who can bring them back. */
function removing(s: WorkspaceState, ids: string[]): Partial<WorkspaceState> {
  const signals = ids.flatMap((id) => s.signals[id] ?? [])
  if (!signals.length) return s
  const { panes, yRanges, bands } = s
  return { ...without(s, (id) => ids.includes(id)), removed: [...s.removed.slice(-19), { signals, panes, yRanges, bands }] }
}

/** Puts signals back where they stood, as far as the lanes are still there. */
function restored(s: WorkspaceState): Partial<WorkspaceState> {
  const last = s.removed.at(-1)
  if (!last) return s
  const removed = s.removed.slice(0, -1)
  const room = MOST_SIGNALS - Object.keys(s.signals).length
  const back = last.signals.filter((x) => !s.signals[x.id] && (!x.recording || s.compared.some((c) => c.id === x.recording))).slice(0, room)
  if (!back.length) return { removed }
  const ids = new Set(back.map((x) => x.id))
  const panes = [...s.panes]
  last.panes.forEach((old, place) => {
    if (!old.signals.some((id) => ids.has(id))) return
    const at = panes.findIndex((p) => p.id === old.id)
    if (at < 0) return void panes.splice(Math.min(place, panes.length), 0, { ...old, signals: old.signals.filter((id) => ids.has(id)) })
    const signals = [...panes[at]!.signals]
    old.signals.forEach((id, i) => { if (ids.has(id)) signals.splice(Math.min(i, signals.length), 0, id) })
    panes[at] = { ...panes[at]!, signals }
  })
  return {
    removed, panes,
    signals: { ...s.signals, ...Object.fromEntries(back.map((x) => [x.id, x])) },
    yRanges: { ...last.yRanges, ...s.yRanges }, bands: { ...last.bands, ...s.bands },
  }
}

export const useWorkspace = create<WorkspaceState>()((set) => ({
  ...initial, most: MOST_SIGNALS, refused: 0,
  reset: () => set(initial),
  // The length of an MF4 file grows while its signals are read, and never shrinks.
  setDuration: (ns, recording) =>
    set((s) => {
      const known = recording ? s.compared.find((c) => c.id === recording) : s
      const duration = Math.max(ns, MIN_SPAN)
      if (!known || (known.duration !== null && known.duration >= duration)) return s
      return lay(s, recording ? { compared: s.compared.map((c) => (c === known ? { ...c, duration } : c)) } : { duration })
    }),
  compare: (recording, offset = 0, letter) =>
    set((s) => {
      const free = LETTERS.filter((l) => !s.compared.some((c) => c.letter === l))
      const mark = free.find((l) => l === letter) ?? free[0]
      if (!mark || s.compared.some((c) => c.id === recording.id)) return s
      const duration = recording.duration === null ? null : Math.max(recording.duration, MIN_SPAN)
      const compared = [...s.compared, { ...recording, duration, offset, letter: mark }].sort((a, b) => a.letter.localeCompare(b.letter))
      return lay(s, { compared })
    }),
  shift: (recording, offset) => set((s) => lay(s, { compared: s.compared.map((c) => (c.id === recording ? { ...c, offset: Math.round(offset) } : c)) })),
  setFirst: (recording, first) => set((s) => lay(s, { compared: s.compared.map((c) => (c.id === recording ? { ...c, first } : c)) })),
  uncompare: (recording) =>
    set((s) => ({ ...lay(s, { compared: s.compared.filter((c) => c.id !== recording) }), ...without(s, (id) => s.signals[id]!.recording === recording) })),
  setView: (view) => set((s) => (s.full ? change(s, { view: clampRange(view, s.full) }) : s)),
  setSpans: (spans) =>
    set((s) => {
      if (Object.entries(spans).every(([id, x]) => same(x, s.spans[id] ?? null))) return s
      const now = { ...s, spans: { ...s.spans, ...spans } }
      return { spans: now.spans, ...seek(now) }
    }),
  fit: () => set((s) => (s.full ? change(s, { view: s.full }) : s)),
  back: () =>
    set((s) => {
      lastChange = 0
      const last = s.history.at(-1)
      // The whole time can be shorter now than it was then.
      return last ? { ...last, view: last.view && s.full && clampRange(last.view, s.full), history: s.history.slice(0, -1), seeking: false } : s
    }),
  rescale: (to) =>
    set((s) => {
      lastChange = 0 // a command is always its own step
      return s.full ? change(s, to.view ? { ...to, view: clampRange(to.view, s.full) } : to) : s
    }),
  adjust: (to) => set((s) => change(s, to)),
  select: (id, add) =>
    set((s) => {
      if (id === null) return { active: null, selected: [] }
      if (!add) return { active: id, selected: [id] }
      const rest = s.selected.filter((x) => x !== id)
      return rest.length < s.selected.length ? { selected: rest, active: rest.at(-1) ?? null } : { selected: [...rest, id], active: id }
    }),
  // Everything in the legend between the active signal and this one.
  selectTo: (id) =>
    set((s) => {
      const ids = lanesInOrder(s).flatMap((p) => p.signals)
      const [from, to] = [ids.indexOf(s.active ?? id), ids.indexOf(id)].sort((a, b) => a - b)
      return { selected: ids.slice(from, to! + 1), active: id }
    }),
  // As in CANape, both switch to single-signal mode, because the selection only counts there.
  selectAll: () =>
    set((s) => {
      const selected = lanesInOrder(s).flatMap((p) => p.signals)
      return { selected, active: s.active ?? selected[0] ?? null, single: true }
    }),
  invertSelection: () =>
    set((s) => {
      const selected = lanesInOrder(s).flatMap((p) => p.signals).filter((id) => !s.selected.includes(id))
      return { selected, active: selected[0] ?? null, single: true }
    }),
  setY: (key, range) =>
    set((s) => {
      const { [key]: _old, ...yRanges } = s.yRanges
      return change(s, { yRanges: range ? { ...yRanges, [key]: range } : yRanges })
    }),
  toggleSamples: () => set((s) => ({ samples: !s.samples })),
  resizePane: (id, weight) =>
    set((s) => ({ panes: s.panes.map((p) => (p.id === id ? { ...p, weight: Math.min(Math.max(weight, 0.15), 20) } : p)) })),
  zoom: (factor, at) =>
    set((s) => {
      if (!s.full || !s.view) return s
      const { start, end } = s.view
      const center = at ?? (start + end) / 2
      return change(s, { view: clampRange({ start: center - (center - start) * factor, end: center + (end - center) * factor }, s.full) })
    }),
  setProbe: (name, ns, dragging = false) =>
    set((s) => {
      if (!s.full) return s
      const t = clamp(ns, s.full)
      const probes = { ...(s.probes ?? { p1: t, p2: t }), [name]: t }
      return { probes, probeCount: withProbe(s.probeCount, name), activeProbe: name, dragging }
    }),
  setActiveProbe: (activeProbe) => set((s) => ({ activeProbe, probeCount: withProbe(s.probeCount, activeProbe) })),
  setProbeCount: (probeCount) => set((s) => ({ probeCount, activeProbe: probeCount < 2 ? 'p1' : s.activeProbe })),
  // Moves the view just enough, for example while stepping through samples.
  showProbe: () =>
    set((s) => {
      if (!s.view || !s.full || !s.probes) return s
      const t = s.probes[s.activeProbe]
      const span = s.view.end - s.view.start
      if (t >= s.view.start && t <= s.view.end) return s
      const start = t < s.view.start ? t - span * 0.1 : t - span * 0.9
      return { view: clampRange({ start, end: start + span }, s.full), seeking: false }
    }),
  setMethod: (method) => set({ method }),
  add: (signal, group, paneId, recording) =>
    set((s) => {
      if (s.signals[signal.id]) return s
      if (Object.keys(s.signals).length >= s.most) return { refused: s.refused + 1 }
      const plotted = plot(signal, group, Object.values(s.signals), recording)
      const panes = paneId
        ? s.panes.map((p) => (p.id === paneId ? { ...p, signals: [...p.signals, signal.id] } : p))
        : [...s.panes, newPane([signal.id], signal.value_table ? 0.6 : 1)]
      return { signals: { ...s.signals, [signal.id]: plotted }, panes, active: signal.id, selected: [signal.id] }
    }),
  // Together in one lane, because 100 lanes would not fit on the screen. All or none for people who can see only a few.
  addMany: (items, paneId) =>
    set((s) => {
      const wanted = new Set([...Object.keys(s.signals), ...items.map((x) => x.signal.id)]).size
      if (s.most < MOST_SIGNALS && wanted > s.most) return { refused: s.refused + 1 }
      const signals = { ...s.signals }
      const ids: string[] = []
      for (const { signal, group, recording } of items) {
        if (signals[signal.id] || Object.keys(signals).length >= MOST_SIGNALS) continue
        signals[signal.id] = plot(signal, group, Object.values(signals), recording)
        ids.push(signal.id)
      }
      if (!ids.length) return s
      const panes = s.panes.some((p) => p.id === paneId)
        ? s.panes.map((p) => (p.id === paneId ? { ...p, signals: [...p.signals, ...ids] } : p))
        : [...s.panes, newPane(ids, 2)]
      return { signals, panes }
    }),
  clear: () => set((s) => ({ ...removing(s, Object.keys(s.signals)), signals: {}, panes: [], active: null, selected: [], yRanges: {}, bands: {}, history: [], home: null })),
  removeSelected: () => set((s) => removing(s, s.selected)),
  reorder: (by) =>
    set((s) => ({
      panes: s.panes.map((p) => {
        const from = p.signals.indexOf(s.active ?? '')
        const to = from + by
        if (from < 0 || to < 0 || to >= p.signals.length) return p
        const signals = [...p.signals]
        ;[signals[from], signals[to]] = [signals[to]!, signals[from]!]
        return { ...p, signals }
      }),
    })),
  selectNext: (by) =>
    set((s) => {
      const ids = lanesInOrder(s).flatMap((p) => p.signals)
      const at = s.active ? ids.indexOf(s.active) : by > 0 ? -1 : ids.length
      const active = ids[Math.min(Math.max(at + by, 0), ids.length - 1)] ?? null
      return { active, selected: active ? [active] : [] }
    }),
  pan: (part) =>
    set((s) => {
      if (!s.full || !s.view) return s
      const shift = (s.view.end - s.view.start) * part
      return change(s, { view: clampRange({ start: s.view.start + shift, end: s.view.end + shift }, s.full) })
    }),
  remove: (...ids) => set((s) => removing(s, ids)),
  restore: () => set(restored),
  // They no longer exist, so they cannot come back either.
  removeGroups: (existing) =>
    set((s) => {
      const gone = (id: string) => !s.signals[id]!.recording && !existing.has(s.signals[id]!.groupId)
      const lost = (x: PlottedSignal) => !x.recording && !existing.has(x.groupId)
      const removed = s.removed.some((r) => r.signals.some(lost)) ? s.removed.map((r) => ({ ...r, signals: r.signals.filter((x) => !lost(x)) })).filter((r) => r.signals.length) : s.removed
      if (Object.keys(s.signals).some(gone)) return { ...without(s, gone), removed }
      return removed === s.removed ? s : { removed }
    }),
  // A signal can get another name, unit or kind while it is in the graph, or be missing in another version of a DBC file.
  refresh: (groups) =>
    set((before) => {
      const there = new Map(groups.map((g) => [g.id, new Set(g.signals.map((x) => x.id))]))
      const missing = (x: PlottedSignal) => !x.recording && there.has(x.groupId) && !there.get(x.groupId)!.has(x.id)
      const some = Object.values(before.signals).some(missing)
      const s = some ? { ...before, ...without(before, (id) => missing(before.signals[id]!)) } : before
      const signals = { ...s.signals }
      for (const group of groups) for (const signal of group.signals) {
        const old = signals[signal.id]
        if (old) signals[signal.id] = { ...old, ...signal, group: group.name }
      }
      const rest = some ? { panes: s.panes, selected: s.selected, active: s.active } : {}
      if (!s.removed.length) return { ...rest, signals }
      const now = new Map(groups.flatMap((g) => g.signals.map((x) => [x.id, { ...x, group: g.name }])))
      return { ...rest, signals, removed: s.removed.map((r) => ({ ...r, signals: r.signals.filter((x) => !missing(x)).map((x) => ({ ...x, ...now.get(x.id) })) })).filter((r) => r.signals.length) }
    }),
  setVisible: (ids, visible) =>
    set((s) => ({ signals: { ...s.signals, ...Object.fromEntries(ids.map((id) => [id, { ...s.signals[id]!, visible }])) } })),
  setStyle: (ids, change) =>
    set((s) => {
      const signals = { ...s.signals }
      const known = ids.filter((id) => signals[id])
      if (change) {
        const { color, ...style } = change
        for (const id of known) signals[id] = { ...signals[id]!, color: color ?? signals[id]!.color, style: { ...signals[id]!.style, ...style } }
      } else {
        const others = Object.values(signals).filter((x) => !known.includes(x.id))
        for (const id of known) others.push(signals[id] = { ...signals[id]!, ...pickColor(others) })
      }
      saveStyles(known.filter((id) => !signals[id]!.recording).map((id) => signals[id]!.name), change)
      return { signals }
    }),
  move: (ids, paneId) =>
    set((s) => {
      const target = s.panes.find((p) => p.id === paneId)
      const moving = ids.filter((id) => s.signals[id] && !target?.signals.includes(id))
      if (!moving.length) return s
      const panes = s.panes.map((p) => {
        const rest = p.signals.filter((x) => !moving.includes(x))
        return { ...p, signals: p === target ? [...rest, ...moving] : rest }
      })
      return { panes: withoutEmpty(target ? panes : [...panes, newPane(moving)]) }
    }),
  swapPanes: (a, b) =>
    set((s) => {
      const [first, second] = [a, b].map((id) => s.panes.find((p) => p.id === id))
      if (!first || !second) return s
      return { panes: s.panes.map((p) => (p === first ? second : p === second ? first : p)) }
    }),
  // Y ranges and bands belong to a lane, so they end with it.
  stack: () => set((s) => ({ panes: s.panes.flatMap((p) => p.signals.map((id) => newPane([id]))), yRanges: {}, bands: {} })),
  overlay: () =>
    set((s) => (s.panes.length < 2 ? s : { panes: [newPane(s.panes.flatMap((p) => p.signals))], yRanges: {}, bands: {} })),
}))
