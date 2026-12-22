import { create } from 'zustand'
import type { Group, Method, SignalInfo } from '../../api/types'

export interface PlottedSignal extends SignalInfo {
  group: string
  groupId: string
  color: number // palette slot, stays with the signal
  dashed: boolean // second use of a color
  visible: boolean
}
export interface Pane { id: string; signals: string[] }
export interface Range { start: number; end: number }
export type ProbeName = 'p1' | 'p2'

export const COLORS = 8

interface WorkspaceState {
  signals: Record<string, PlottedSignal>
  panes: Pane[]
  full: Range | null // whole recording
  view: Range | null // null: everything
  probes: Record<ProbeName, number> | null
  activeProbe: ProbeName
  dragging: boolean
  method: Method

  reset: () => void
  setDuration: (ns: number) => void
  setView: (view: Range) => void
  fit: () => void
  zoom: (factor: number, at?: number) => void
  setProbe: (name: ProbeName, ns: number, dragging?: boolean) => void
  setActiveProbe: (name: ProbeName) => void
  setMethod: (method: Method) => void
  add: (signal: SignalInfo, group: Group, paneId?: string) => void
  remove: (id: string) => void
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
const newPane = (signals: string[]): Pane => ({ id: `pane-${nextPane++}`, signals })
const withoutEmpty = (panes: Pane[]) => panes.filter((p) => p.signals.length)

const initial = {
  signals: {}, panes: [], full: null, view: null, probes: null,
  activeProbe: 'p1' as const, dragging: false, method: 'previous' as const,
}

/** Keep a range inside the recording without changing its length when possible. */
export function clampRange(range: Range, full: Range): Range {
  const length = Math.min(Math.max(Math.round(range.end - range.start), MIN_SPAN), full.end - full.start)
  const start = Math.round(Math.min(Math.max(range.start, full.start), full.end - length))
  return { start, end: start + length }
}

/** First palette slot that is not in use, so existing signals never change color. */
export function pickColor(signals: PlottedSignal[]): Pick<PlottedSignal, 'color' | 'dashed'> {
  for (const dashed of [false, true]) {
    for (let color = 0; color < COLORS; color++) {
      if (!signals.some((s) => s.color === color && s.dashed === dashed)) return { color, dashed }
    }
  }
  return { color: signals.length % COLORS, dashed: true }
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
  setView: (view) => set((s) => (s.full ? { view: clampRange(view, s.full) } : s)),
  fit: () => set((s) => ({ view: s.full })),
  zoom: (factor, at) =>
    set((s) => {
      if (!s.full || !s.view) return s
      const { start, end } = s.view
      const center = at ?? (start + end) / 2
      return { view: clampRange({ start: center - (center - start) * factor, end: center + (end - center) * factor }, s.full) }
    }),
  setProbe: (name, ns, dragging = false) =>
    set((s) => {
      if (!s.full) return s
      const t = Math.round(Math.min(Math.max(ns, s.full.start), s.full.end))
      const probes = { ...(s.probes ?? { p1: t, p2: t }), [name]: t }
      return { probes, activeProbe: name, dragging }
    }),
  setActiveProbe: (activeProbe) => set({ activeProbe }),
  setMethod: (method) => set({ method }),
  add: (signal, group, paneId) =>
    set((s) => {
      if (s.signals[signal.id]) return s
      const plotted: PlottedSignal = {
        ...signal, group: group.name, groupId: group.id, visible: true, ...pickColor(Object.values(s.signals)),
      }
      const panes = paneId
        ? s.panes.map((p) => (p.id === paneId ? { ...p, signals: [...p.signals, signal.id] } : p))
        : [...s.panes, newPane([signal.id])]
      return { signals: { ...s.signals, [signal.id]: plotted }, panes }
    }),
  remove: (id) =>
    set((s) => {
      const { [id]: _removed, ...signals } = s.signals
      return { signals, panes: withoutEmpty(s.panes.map((p) => ({ ...p, signals: p.signals.filter((x) => x !== id) }))) }
    }),
  removeGroups: (existing) =>
    set((s) => {
      const signals = Object.fromEntries(Object.entries(s.signals).filter(([, x]) => existing.has(x.groupId)))
      if (Object.keys(signals).length === Object.keys(s.signals).length) return s
      return { signals, panes: withoutEmpty(s.panes.map((p) => ({ ...p, signals: p.signals.filter((x) => signals[x]) }))) }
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
