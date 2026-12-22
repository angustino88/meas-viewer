import { create } from 'zustand'
import type { Group, Method, SignalInfo } from '../../api/types'

export interface PlottedSignal extends SignalInfo {
  group: string
  groupId: string
  color: number // palette slot, stays with the signal
  dashed: boolean // second use of a color
  visible: boolean
}
/** One lane of the graph. `weight` is its share of the height. */
export interface Pane { id: string; signals: string[]; weight: number }
export interface Range { start: number; end: number }
export type ProbeName = 'p1' | 'p2'

export const COLORS = 8
export const MOST_SIGNALS = 500 // the server answers for this many at once

interface WorkspaceState {
  signals: Record<string, PlottedSignal>
  panes: Pane[]
  full: Range | null // whole recording
  view: Range | null // null: everything
  probes: Record<ProbeName, number> | null
  activeProbe: ProbeName
  dragging: boolean
  method: Method
  active: string | null // selected signal
  yRanges: Record<string, [number, number]> // set by hand, by yKey()
  history: Range[] // earlier views, for "back"
  samples: boolean // show sample points and their details

  reset: () => void
  setDuration: (ns: number) => void
  setView: (view: Range) => void
  fit: () => void
  back: () => void
  select: (id: string | null) => void
  setY: (key: string, range: [number, number] | null) => void
  fitY: () => void
  toggleSamples: () => void
  resizePane: (id: string, weight: number) => void
  zoom: (factor: number, at?: number) => void
  setProbe: (name: ProbeName, ns: number, dragging?: boolean) => void
  setActiveProbe: (name: ProbeName) => void
  showProbe: () => void
  setMethod: (method: Method) => void
  add: (signal: SignalInfo, group: Group, paneId?: string) => void
  addMany: (items: { signal: SignalInfo; group: Group }[]) => void
  remove: (id: string) => void
  clear: () => void
  isolate: (id: string) => void
  selectNext: (by: -1 | 1) => void
  pan: (part: number) => void
  removeGroups: (existing: Set<string>) => void
  toggle: (id: string) => void
  setColor: (id: string, color: number) => void
  move: (id: string, paneId: string | null) => void
  movePane: (id: string, by: -1 | 1) => void
  stack: () => void
  overlay: () => void
}

const MIN_SPAN = 100 // ns
let nextPane = 1
const newPane = (signals: string[], weight = 1): Pane => ({ id: `pane-${nextPane++}`, signals, weight })
const withoutEmpty = (panes: Pane[]) => panes.filter((p) => p.signals.length)

const initial = {
  signals: {}, panes: [], full: null, view: null, probes: null,
  activeProbe: 'p1' as const, dragging: false, method: 'previous' as const,
  active: null, yRanges: {}, history: [], samples: true,
}

/** Keep a range inside the recording without changing its length when possible. */
export function clampRange(range: Range, full: Range): Range {
  const length = Math.min(Math.max(Math.round(range.end - range.start), MIN_SPAN), full.end - full.start)
  const start = Math.round(Math.min(Math.max(range.start, full.start), full.end - length))
  return { start, end: start + length }
}

/** The palette slot with the fewest signals, so existing signals never change color. */
export function pickColor(signals: PlottedSignal[]): Pick<PlottedSignal, 'color' | 'dashed'> {
  const used = Array<number>(COLORS * 2).fill(0)
  for (const s of signals) used[s.color + (s.dashed ? COLORS : 0)]!++
  const slot = used.indexOf(Math.min(...used))
  return { color: slot % COLORS, dashed: slot >= COLORS }
}

export const yKey = (paneId: string, scale: string) => `${paneId}|${scale}`

const GESTURE = 500 // ms
let lastChange = 0

/** Changes the view and remembers the old one. One wheel or drag gesture is one step back. */
function changeView(s: WorkspaceState, view: Range): Partial<WorkspaceState> {
  const now = Date.now()
  const same = s.view && s.view.start === view.start && s.view.end === view.end
  const remember = s.view && !same && now - lastChange > GESTURE
  lastChange = now
  return remember ? { view, history: [...s.history.slice(-49), s.view!] } : { view }
}

export const useWorkspace = create<WorkspaceState>()((set) => ({
  ...initial,
  reset: () => set(initial),
  setDuration: (ns) =>
    set((s) => {
      const full = { start: 0, end: Math.max(ns, MIN_SPAN) }
      if (s.full && s.full.end >= full.end) return s
      const wholeShown = !s.view || !s.full || (s.view.start === s.full.start && s.view.end === s.full.end)
      return {
        full,
        view: wholeShown ? full : s.view,
        probes: s.probes ?? { p1: Math.round(full.end * 0.25), p2: Math.round(full.end * 0.75) },
      }
    }),
  setView: (view) => set((s) => (s.full ? changeView(s, clampRange(view, s.full)) : s)),
  fit: () => set((s) => (s.full ? changeView(s, s.full) : s)),
  back: () =>
    set((s) => {
      lastChange = 0
      return s.history.length ? { view: s.history.at(-1)!, history: s.history.slice(0, -1) } : s
    }),
  select: (active) => set({ active }),
  setY: (key, range) =>
    set((s) => {
      const { [key]: _old, ...yRanges } = s.yRanges
      return { yRanges: range ? { ...yRanges, [key]: range } : yRanges }
    }),
  fitY: () => set({ yRanges: {} }),
  toggleSamples: () => set((s) => ({ samples: !s.samples })),
  resizePane: (id, weight) =>
    set((s) => ({ panes: s.panes.map((p) => (p.id === id ? { ...p, weight: Math.min(Math.max(weight, 0.15), 20) } : p)) })),
  zoom: (factor, at) =>
    set((s) => {
      if (!s.full || !s.view) return s
      const { start, end } = s.view
      const center = at ?? (start + end) / 2
      return changeView(s, clampRange({ start: center - (center - start) * factor, end: center + (end - center) * factor }, s.full))
    }),
  setProbe: (name, ns, dragging = false) =>
    set((s) => {
      if (!s.full) return s
      const t = Math.round(Math.min(Math.max(ns, s.full.start), s.full.end))
      const probes = { ...(s.probes ?? { p1: t, p2: t }), [name]: t }
      return { probes, activeProbe: name, dragging }
    }),
  setActiveProbe: (activeProbe) => set({ activeProbe }),
  // Moves the view just enough, for example while stepping through samples.
  showProbe: () =>
    set((s) => {
      if (!s.view || !s.full || !s.probes) return s
      const t = s.probes[s.activeProbe]
      const span = s.view.end - s.view.start
      if (t >= s.view.start && t <= s.view.end) return s
      const start = t < s.view.start ? t - span * 0.1 : t - span * 0.9
      return { view: clampRange({ start, end: start + span }, s.full) }
    }),
  setMethod: (method) => set({ method }),
  add: (signal, group, paneId) =>
    set((s) => {
      if (s.signals[signal.id] || Object.keys(s.signals).length >= MOST_SIGNALS) return s
      const plotted: PlottedSignal = {
        ...signal, group: group.name, groupId: group.id, visible: true, ...pickColor(Object.values(s.signals)),
      }
      const panes = paneId
        ? s.panes.map((p) => (p.id === paneId ? { ...p, signals: [...p.signals, signal.id] } : p))
        : [...s.panes, newPane([signal.id], signal.value_table ? 0.6 : 1)]
      return { signals: { ...s.signals, [signal.id]: plotted }, panes, active: signal.id }
    }),
  // Together in one lane, because 100 lanes would not fit on the screen.
  addMany: (items) =>
    set((s) => {
      const signals = { ...s.signals }
      const ids: string[] = []
      for (const { signal, group } of items) {
        if (signals[signal.id] || Object.keys(signals).length >= MOST_SIGNALS) continue
        signals[signal.id] = { ...signal, group: group.name, groupId: group.id, visible: true, ...pickColor(Object.values(signals)) }
        ids.push(signal.id)
      }
      return ids.length ? { signals, panes: [...s.panes, newPane(ids, 2)] } : s
    }),
  clear: () => set({ signals: {}, panes: [], active: null, yRanges: {} }),
  // Hides all other signals, and shows them again the second time.
  isolate: (id) =>
    set((s) => {
      const alone = Object.values(s.signals).every((x) => x.visible === (x.id === id))
      return { signals: Object.fromEntries(Object.entries(s.signals).map(([k, x]) => [k, { ...x, visible: alone || k === id }])) }
    }),
  selectNext: (by) =>
    set((s) => {
      const ids = s.panes.flatMap((p) => p.signals)
      const at = s.active ? ids.indexOf(s.active) : by > 0 ? -1 : ids.length
      return { active: ids[Math.min(Math.max(at + by, 0), ids.length - 1)] ?? null }
    }),
  pan: (part) =>
    set((s) => {
      if (!s.full || !s.view) return s
      const shift = (s.view.end - s.view.start) * part
      return changeView(s, clampRange({ start: s.view.start + shift, end: s.view.end + shift }, s.full))
    }),
  remove: (id) =>
    set((s) => {
      const { [id]: _removed, ...signals } = s.signals
      const active = s.active === id ? null : s.active
      return { active, signals, panes: withoutEmpty(s.panes.map((p) => ({ ...p, signals: p.signals.filter((x) => x !== id) }))) }
    }),
  removeGroups: (existing) =>
    set((s) => {
      const signals = Object.fromEntries(Object.entries(s.signals).filter(([, x]) => existing.has(x.groupId)))
      if (Object.keys(signals).length === Object.keys(s.signals).length) return s
      const active = s.active && signals[s.active] ? s.active : null
      return { active, signals, panes: withoutEmpty(s.panes.map((p) => ({ ...p, signals: p.signals.filter((x) => signals[x]) }))) }
    }),
  toggle: (id) =>
    set((s) => ({ signals: { ...s.signals, [id]: { ...s.signals[id]!, visible: !s.signals[id]!.visible } } })),
  setColor: (id, color) =>
    set((s) => ({ signals: { ...s.signals, [id]: { ...s.signals[id]!, color, dashed: false } } })),
  move: (id, paneId) =>
    set((s) => {
      if (s.panes.find((p) => p.id === paneId)?.signals.includes(id)) return s
      const panes = s.panes.map((p) => {
        const rest = p.signals.filter((x) => x !== id)
        return { ...p, signals: p.id === paneId ? [...rest, id] : rest }
      })
      return { panes: withoutEmpty(paneId ? panes : [...panes, newPane([id])]) }
    }),
  movePane: (id, by) =>
    set((s) => {
      const from = s.panes.findIndex((p) => p.id === id)
      const to = from + by
      if (from < 0 || to < 0 || to >= s.panes.length) return s
      const panes = [...s.panes]
      ;[panes[from], panes[to]] = [panes[to]!, panes[from]!]
      return { panes }
    }),
  stack: () => set((s) => ({ panes: s.panes.flatMap((p) => p.signals.map((id) => newPane([id]))) })),
  overlay: () =>
    set((s) => (s.panes.length < 2 ? s : { panes: [newPane(s.panes.flatMap((p) => p.signals))] })),
}))
