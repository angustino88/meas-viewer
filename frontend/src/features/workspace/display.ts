import { api } from '../../api/client'
import type { Group, Method } from '../../api/types'
import { comparedSources, findSignal, type Found, type SignalRef } from './compare'
import type { BottomPanel } from './shortcuts'
import { type AxisMode, newPane, type PlottedSignal, type ProbeCount, type ProbeName, type Range, useWorkspace, yKey } from './store'
import { cleanStyle, DEFAULT_STYLE, type SignalStyle } from './style'

/**
 * What the graph shows, in a form that can be saved. Signals are described by their names,
 * so that a display made for one recording can be opened with every other one.
 */
interface SavedSignal extends SignalRef {
  recording?: string // letter, for signals of a recording to compare with
  color: number
  style: SignalStyle
  visible: boolean
}
interface SavedPane {
  weight: number
  signals: SavedSignal[]
  stacked: number[] // positions in `signals`
  y: Record<string, [number, number]> // axes scaled by hand, see `portable`
}
interface SavedComputed { name: string; unit: string; formula: string; inputs: Record<string, SignalRef> }
export interface Display {
  version: 1
  panes: SavedPane[]
  computed: SavedComputed[] // created in recordings that do not have them
  axisMode: AxisMode
  single: boolean
  grid: boolean
  yAxis: boolean
  samples: boolean
  method: Method
}
/** The state of one recording when it was last open. */
export interface Session extends Display {
  at: number
  full: Range | null // of the open recording alone
  compared: { id: string; letter: string; filename: string; offset: number }[]
  view: Range | null
  probes: Record<ProbeName, number> | null
  probeCount?: ProbeCount // not in older sessions
  bottom: BottomPanel | null
}

type State = ReturnType<typeof useWorkspace.getState>

const refOf = ({ signal, group }: Found): SignalRef => ({ name: signal.name, group: group.name, source: group.source })

/** The name of a Y axis can contain the ID of a signal, which is different in every recording. */
function portable(key: string, ids: string[]): string | null {
  const [, kind, id] = /^(state|band):(.*)$/.exec(key) ?? []
  if (!kind) return key
  const at = ids.indexOf(id!)
  return at < 0 ? null : `${kind}#${at}`
}
function resolved(key: string, ids: (string | null)[]): string | null {
  const [, kind, at] = /^(state|band)#(\d+)$/.exec(key) ?? []
  if (!kind) return key
  const id = ids[Number(at)]
  return id ? `${kind}:${id}` : null
}

export function capture(s: State, groups: Group[], others = comparedSources()): Display {
  const idsOf = (groups: Group[]) => groups.flatMap((group) => group.signals.map((signal) => [signal.id, { signal, group }] as const))
  const byId = new Map(idsOf(groups))
  const compared = new Map(others.flatMap(({ letter, groups }) => idsOf(groups).map(([id, found]) => [id, { ...refOf(found), recording: letter! }] as const)))
  const saved = (id: string) => { const own = byId.get(id); return own ? refOf(own) : compared.get(id) }
  const computed = new Map<string, SavedComputed>()
  /** With everything it is calculated from, inputs first. */
  function addComputed({ signal }: Found) {
    if (!signal.formula || computed.has(signal.id)) return
    const inputs: Record<string, SignalRef> = {}
    for (const [alias, id] of Object.entries(signal.inputs ?? {})) {
      const input = byId.get(id)
      if (!input) return // its DBC was detached
      addComputed(input)
      inputs[alias] = refOf(input)
    }
    computed.set(signal.id, { name: signal.name, unit: signal.unit, formula: signal.formula, inputs })
  }
  const panes = s.panes.map((pane): SavedPane => {
    const ids = pane.signals.filter(saved)
    for (const id of ids) if (byId.has(id)) addComputed(byId.get(id)!)
    const prefix = yKey(pane.id, '')
    const y = Object.entries(s.yRanges).flatMap(([key, range]) => {
      const name = key.startsWith(prefix) ? portable(key.slice(prefix.length), ids) : null
      return name === null ? [] : [[name, range] as const]
    })
    return {
      weight: pane.weight,
      signals: ids.map((id) => { const { color, style, visible } = s.signals[id]!; return { ...saved(id)!, color, style, visible } }),
      stacked: (s.bands[pane.id] ?? []).map((id) => ids.indexOf(id)).filter((i) => i >= 0),
      y: Object.fromEntries(y),
    }
  })
  const { axisMode, single, grid, yAxis, samples, method } = s
  return { version: 1, panes: panes.filter((p) => p.signals.length), computed: [...computed.values()], axisMode, single, grid, yAxis, samples, method }
}

/** Replaces the graph. Returns the names of signals that the recordings do not have. */
export function apply(display: Display, groups: Group[], others = comparedSources()): string[] {
  const missing: string[] = []
  const signals: Record<string, PlottedSignal> = {}
  const yRanges: State['yRanges'] = {}
  const bands: State['bands'] = {}
  const panes = display.panes.flatMap((saved) => {
    const ids = saved.signals.map((ref) => {
      const source = ref.recording ? others.find((o) => o.letter === ref.recording) : { recording: null, groups }
      const found = source && findSignal(ref, source.groups)
      if (!found || signals[found.signal.id]) {
        if (!found) missing.push(ref.recording ? `${ref.name} (${ref.recording})` : ref.name)
        return null
      }
      const { signal, group } = found
      const style = cleanStyle({ ...ref.style, color: ref.color })
      const { color = 0, ...rest } = style
      signals[signal.id] = { ...signal, group: group.name, groupId: group.id, recording: source!.recording, color, style: { ...DEFAULT_STYLE, ...rest }, visible: ref.visible !== false }
      return signal.id
    })
    const present = ids.filter((id) => id !== null)
    if (!present.length) return []
    const pane = newPane(present, saved.weight)
    const stacked = saved.stacked.flatMap((i) => ids[i] ?? [])
    if (stacked.length > 1) bands[pane.id] = stacked
    for (const [key, range] of Object.entries(saved.y)) {
      const name = resolved(key, ids)
      if (name) yRanges[yKey(pane.id, name)] = range
    }
    return [pane]
  })
  const { axisMode, single, grid, yAxis, samples, method } = display
  useWorkspace.setState({ signals, panes, yRanges, bands, axisMode, single, grid, yAxis, samples, method, active: null, selected: [], show: 'all', history: [], home: null })
  return missing
}

/** Creates the computed signals of a display that this recording does not have yet. */
export async function createComputed(display: Display, measurementId: string, groups: Group[], reload: () => Promise<Group[]>): Promise<Group[]> {
  let now = groups
  const wanted = new Set(display.panes.flatMap((p) => p.signals.filter((ref) => !ref.recording && !findSignal(ref, groups)).map((ref) => ref.name)))
  // Inputs come first in the list. What needs one that cannot be created is left out.
  const needed = display.computed.filter((c) => !groups.some((g) => g.kind === 'computed' && g.name === c.name))
  for (const c of needed) {
    const used = wanted.has(c.name) || needed.some((x) => Object.values(x.inputs).some((ref) => ref.name === c.name))
    const inputs = Object.entries(c.inputs).map(([alias, ref]) => [alias, findSignal(ref, now)?.signal.id] as const)
    if (!used || inputs.some(([, id]) => !id)) continue
    await api.saveComputed(measurementId, { name: c.name, unit: c.unit, formula: c.formula, inputs: Object.fromEntries(inputs) as Record<string, string> })
    now = await reload()
  }
  return now
}

const isRange = (v: unknown): v is [number, number] => Array.isArray(v) && v.length === 2 && v.every(Number.isFinite) && v[0] < v[1]
const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === 'object' && !Array.isArray(v)
const isRef = (v: unknown) => isObject(v) && ['name', 'group', 'source'].every((k) => typeof v[k] === 'string')

/** What was saved, if this version understands it. It may be damaged or from a newer one. */
export function parseDisplay(value: unknown): Display | null {
  if (!isObject(value) || value.version !== 1 || !Array.isArray(value.panes) || !value.panes.every((p) => isObject(p) && Array.isArray(p.signals) && p.signals.every(isRef))) return null
  const saved = value as unknown as Partial<Display> & { panes: Partial<SavedPane>[] }
  const flag = (v: unknown, usual: boolean) => (typeof v === 'boolean' ? v : usual)
  return {
    version: 1,
    panes: saved.panes.map((p) => ({
      weight: Number.isFinite(p.weight) ? Math.min(Math.max(p.weight!, 0.15), 20) : 1,
      signals: p.signals!,
      stacked: Array.isArray(p.stacked) ? p.stacked.filter(Number.isInteger) : [],
      y: isObject(p.y) ? Object.fromEntries(Object.entries(p.y).filter(([, r]) => isRange(r))) : {},
    })),
    computed: Array.isArray(saved.computed) ? saved.computed.filter((c) => isObject(c) && typeof c.name === 'string' && typeof c.formula === 'string' && isObject(c.inputs) && Object.values(c.inputs).every(isRef)) : [],
    axisMode: saved.axisMode === 'x' || saved.axisMode === 'y' ? saved.axisMode : 'xy',
    single: flag(saved.single, false), grid: flag(saved.grid, true), yAxis: flag(saved.yAxis, true), samples: flag(saved.samples, true),
    method: ['previous', 'nearest', 'linear', 'exact'].includes(saved.method as string) ? saved.method! : 'previous',
  }
}
